"""
CFB end to end through the HTTP API, on the league-generic path.

  1. Gating: a planned league is invisible until previewed (or made live),
     and NFL doesn't leak onto the generic routes.
  2. Schedule and game: market-anchored, home-positive spread.
  3. Pricing: market centre where a line is posted, model where not; every
     ladder rung equals the single-line price.
  4. A CFB bet: accepted with generic refs only, linked to the next meeting,
     snapshotted by the CFB model, named from CFB tables (NOT the NFL ones -
     the ids deliberately collide), and settled from the final score.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta

DB = "/tmp/fieldday_cfbapi.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import random  # noqa: E402

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLTeam  # noqa: E402
from gamelines.models import LeagueGame, LeagueTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = date.today()
db.add_all([User(id=1, email="t@example.com", age_confirmed_at=datetime(2026, 1, 1)),
            # An NFL team with id 1 - the same id as a CFB team below. If any
            # CFB path reads NFL tables, this name shows up.
            NFLTeam(id=1, team_abbr="KC", team_name="Kansas City Chiefs")])
rng = random.Random(5)
TEAMS = {1: ("Alabama", "ALA", 14), 2: ("Auburn", "AUB", 6), 3: ("Georgia", "UGA", 16),
         4: ("Vanderbilt", "VAN", -6), 5: ("Furman", None, -20)}
for tid, (name, abbr, _) in TEAMS.items():
    db.add(LeagueTeam(id=tid, league="cfb", ext_id=str(tid), name=name, abbr=abbr,
                      classification="fcs" if tid == 5 else "fbs", color="#9e1b32"))
gid = 0
for season in (2025, 2026):
    for week in range(10):
        day = TODAY - timedelta(days=7 * (20 - week)) if season == 2025 else TODAY - timedelta(days=7 * (10 - week))
        for h, a in ((1, 2), (3, 4), (2, 3), (4, 5), (1, 5), (3, 1)):
            gid += 1
            m = TEAMS[h][2] - TEAMS[a][2] + 3 + rng.gauss(0, 10)
            db.add(LeagueGame(league="cfb", ext_id=f"g{gid}", season=season, week=week + 1,
                              game_date=day, home_team_id=h, away_team_id=a,
                              home_score=max(0, int(28 + m / 2)), away_score=max(0, int(28 - m / 2)),
                              completed=True, market_home_margin=round((TEAMS[h][2] - TEAMS[a][2] + 3) * 2) / 2,
                              market_total=55.5))
# Upcoming: Alabama hosts Auburn with a line; Georgia hosts Vanderbilt without one.
db.add(LeagueGame(id=900, league="cfb", ext_id="next1", season=2026, week=11,
                  game_date=TODAY + timedelta(days=3), home_team_id=1, away_team_id=2,
                  market_home_margin=7.0, market_total=52.5))
db.add(LeagueGame(id=901, league="cfb", ext_id="next2", season=2026, week=11,
                  game_date=TODAY + timedelta(days=3), home_team_id=3, away_team_id=4))
db.commit()

main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)

# === 1. Gating =======================================================================
print("--- gating ---")
# CFB is live (22 Sept 2026); gating is exercised on EPL, still planned.
check("CFB is listed", "cfb" in [x["id"] for x in client.get("/leagues").json()], True)
check("NFL isn't served on the generic routes", client.get("/leagues/nfl/schedule").status_code, 404)
os.environ["FIELDDAY_PREVIEW_LEAGUES"] = ""
check("a planned league is hidden", client.get("/leagues/worldcup/schedule").status_code, 404)
check("and not listed", "worldcup" in [x["id"] for x in client.get("/leagues").json()], False)
os.environ["FIELDDAY_PREVIEW_LEAGUES"] = "worldcup"
check("previewing serves it", client.get("/leagues/worldcup/schedule").status_code, 200)
check("and lists it", "worldcup" in [x["id"] for x in client.get("/leagues").json()], True)
os.environ["FIELDDAY_PREVIEW_LEAGUES"] = ""

# Market-anchored assertions below; the model-centred mode is checked at the end.
from gamelines import pricing as _pricing  # noqa: E402
_pricing.GAME_LINE_CENTRE = "market"

# === 2. Schedule and game ============================================================
print("--- schedule ---")
sched = client.get("/leagues/cfb/schedule").json()
up = {g["game_id"]: g for g in sched}
check("upcoming games listed", sorted(up), [900, 901])
check("spread is home-positive (Alabama -7 at home = +7)", up[900]["spread_line"], 7.0)
check("names from CFB tables", up[900]["home_team_name"], "Alabama")
game = client.get("/leagues/cfb/games/900").json()
check("home spread tile = the market", game["home"]["SPREAD"], 7.0)
check("away spread tile mirrors", game["away"]["SPREAD"], -7.0)
check("moneyline tile names the favourite", game["home"]["MONEYLINE"], "Alabama")

# === 3. Pricing ======================================================================
print("--- pricing ---")
def price(g, team, market, extra=""):
    return client.post(f"/leagues/cfb/games/{g}/price?team_id={team}&market={market}{extra}").json()


p = price(900, 1, "SPREAD")
check("market-anchored", (p["line_source"], p["projected_stat"], p["fair_line"]), ("market", 7.0, 7.0))
check("model estimate beside it", isinstance(p["model_estimate"], float), True)
check("breakdown reconciles to the model margin",
      round(p["breakdown"][0]["value"] + sum(s.get("delta", 0) for s in p["breakdown"][1:-1]), 1),
      round(p["breakdown"][-1]["value"], 1))
nol = price(901, 3, "SPREAD")
check("no line -> the model is the centre", nol["line_source"], "model")
check("Georgia (strong) favoured over Vanderbilt by the model", nol["projected_stat"] > 5, True)
L = price(900, 2, "SPREAD")["ladder"]
for idx in (0, len(L["over_pct"]) // 2, len(L["over_pct"]) - 1):
    line = L["start"] + idx * L["step"]
    single = price(900, 2, "SPREAD", f"&line={line}&direction=UNDER")
    check(f"rung {line} UNDER == single-line price", single["likelihood"]["percentage"], L["under_pct"][idx])
check("a team not in the game can't be priced",
      client.post("/leagues/cfb/games/900/price?team_id=3&market=SPREAD").status_code, 404)

_pricing.GAME_LINE_CENTRE = "model"
pm = price(900, 1, "SPREAD")
check("model mode: our margin is the headline, posted line still reported",
      (pm["line_source"], pm["projected_stat"] == round(pm["model_estimate"], 1) or pm["projected_stat"] == pm["model_estimate"],
       pm["market_line"]), ("model", True, 7.0))
_pricing.GAME_LINE_CENTRE = "market"

# === 3b. Slate board ================================================================
print("--- board ---")
# More upcoming games with lines so every section has something to show.
db.add(LeagueGame(id=902, league="cfb", ext_id="next3", season=2026, week=11,
                  game_date=TODAY + timedelta(days=4), home_team_id=4, away_team_id=3,
                  market_home_margin=-2.0, market_total=61.5))
db.add(LeagueGame(id=903, league="cfb", ext_id="next4", season=2026, week=11,
                  game_date=TODAY + timedelta(days=4), home_team_id=5, away_team_id=1,
                  market_home_margin=-30.0, market_total=44.5))
db.commit()
b = client.get("/leagues/cfb/board").json()
sec = {x["key"]: x for x in b["sections"]}
check("board has its five sections", list(sec), ["upsets", "coin_flips", "shootouts", "grinders", "model_gaps"])
check("counts only upcoming games", (b["games"], b["priced_games"]), (4, 3))
ups = sec["upsets"]["items"]
check("upset watch lists underdogs only", all(
    (i["side"] == "away") == (i["game"]["spread_line"] > 0) for i in ups), True)
check("best upset chance first (Vanderbilt +2 at home)", ups[0]["team_name"], "Vanderbilt")
check("a 30-point dog isn't an upset candidate", any(i["team_name"] == "Furman" for i in ups), False)
check("coin flips are spreads <= 3.5", [i["game"]["game_id"] for i in sec["coin_flips"]["items"]], [902])
check("shootouts: highest total first", sec["shootouts"]["items"][0]["game"]["total_line"], 61.5)
check("defensive battles: lowest total first", sec["grinders"]["items"][0]["game"]["total_line"], 44.5)
check("our-lean section is short and plain", (sec["model_gaps"]["title"], len(sec["model_gaps"]["blurb"]) < 60), ("Our Lean", True))
check("every item can open its game on the right side",
      all(i["side"] in ("home", "away") and i["market"] for s_ in b["sections"] for i in s_["items"]), True)
check("NFL has no board (legacy league)", client.get("/leagues/nfl/board").status_code, 404)
# Keep the bet test below independent of these extra games.
db.query(LeagueGame).filter(LeagueGame.id.in_([902, 903])).delete()
db.commit()

# === 4. A CFB bet, end to end ========================================================
print("--- bet ---")
payload = dict(sport="FOOTBALL", league="cfb", prop_type="SPREAD", line=3.5, direction="OVER",
               is_home=True, opponent_team_id=2, subject_kind="team", subject_ref="1")
r = client.post("/bets", json=payload)
check("CFB bet accepted", r.status_code, 200)
bet = r.json()
check("linked to the next meeting", (bet.get("league"), bet.get("game_link_source")), ("cfb", "inferred"))
check("named from CFB tables, not NFL (ids collide on purpose)",
      (bet["team_name"], bet["opponent_name"]), ("Alabama", "Auburn"))
check("model snapshot taken", bet.get("model_p_hit") is not None, True)
check("model version is CFB's", str(bet.get("model_version", "")).startswith("cfb-"), True)
# Dec 2026: CFB has player props now (CFBD box scores), so player picks are
# allowed; the team-markets-only refusal moved to leagues without them.
from core import leagues as _lg  # noqa: E402
check("CFB player picks are allowed now (player props from CFBD)", _lg.get("cfb").has_player_markets, True)

db.query(LeagueGame).filter(LeagueGame.id == 900).update({"home_score": 31, "away_score": 24,
                                                          "completed": True})
db.commit()
res = client.post("/bets/resolve").json()
settled = {b["id"]: b for b in res["bets"]}
check("settled from the final score", settled.get(bet["id"], {}).get("status"), "WON")   # won by 7 > 3.5
check("actual margin recorded", settled.get(bet["id"], {}).get("actual_value"), 7.0)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
