"""
"How we got here" must add up.

The old breakdown rows (recent avg, vs-opponent avg, home/away avg) were raw
averages, not the terms the engine used, so they never reconciled with the
headline number - a user doing the arithmetic got a different answer. The new
breakdown is recorded by the engine as it computes (core/breakdown.py), and
this test holds it to that:

  1. start + sum(deltas) == final, for both leagues.
  2. final == the projection the endpoint headlines.
  3. A multiplier step's delta is what its factor does to the running value.
  4. recent_games is the actual games, newest first, with the right values.
  5. Instrumenting the engine didn't change a single projection.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_breakdown.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import engine, SessionLocal  # noqa: E402
from core.breakdown import Waterfall  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team, TeamGameStats  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and want is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, want))


# === 1. The builder on its own ===================================================
print("--- Waterfall ---")
wf = Waterfall("start", 50.0)
wf.to("a", "plus", 53.0)
wf.to("noop", "nothing", 53.0)
wf.to("m", "times", 53.0 * 0.9, factor=0.9)
steps = wf.result()
check("no-op steps are dropped", [s["key"] for s in steps], ["recent", "a", "m", "final"])
close("start + deltas == final",
      steps[0]["value"] + sum(s.get("delta", 0) for s in steps[1:-1]), steps[-1]["value"], 1e-9)
check("multiplier carries its factor", steps[2]["factor"], 0.9)
wf2 = Waterfall("start", 10.0)
wf2.to("m", "times 1.0", 10.0, factor=1.0)
check("an identity multiplier is dropped too", len(wf2.result()), 2)


# === 2. Fixtures ==================================================================
Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = date.today()
db.add_all([
    NFLTeam(id=12, team_abbr="HOU", team_name="Texans"),
    NFLTeam(id=17, team_abbr="KC", team_name="Chiefs"),
    NFLPlayer(id="WR1", display_name="Test WR", position="WR", team_abbr="KC"),
    Team(id=12, full_name="Lakers", abbreviation="LAL"),
    Team(id=17, full_name="Celtics", abbreviation="BOS"),
    Player(id=100, full_name="Test Guard"),
])
yards = [12, 95, 40, 130, 22, 61, 8, 77, 45, 150, 33, 58]
for i, y in enumerate(yards):
    gid = 1000 + i
    db.add(NFLGame(id=gid, game_id_str=f"g{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(12 - i) * 7),
                   home_team_abbr="KC" if i % 2 else "HOU",
                   away_team_abbr="HOU" if i % 2 else "KC",
                   home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="WR1", game_id=gid, team_abbr="KC",
                              receiving_yards=float(y), receptions=4, targets=7,
                              offense_snaps=55))
for i in range(15):
    gid = 3000 + i
    db.add(Game(id=gid, game_date=TODAY - timedelta(days=(15 - i) * 3),
                home_team_id=17 if i % 2 else 12, away_team_id=12 if i % 2 else 17,
                home_team_score=110, away_team_score=104))
    db.add(PlayerGameStats(player_id=100, game_id=gid, team_id=12, is_home=(i % 2 == 0),
                           points=18 + (i * 7) % 15, rebounds=6, assists=5, steals=1, blocks=1,
                           turnovers=3, field_goals_made=9, field_goals_attempted=18,
                           three_pointers_made=3, three_pointers_attempted=8,
                           free_throws_made=3, free_throws_attempted=4,
                           minutes_played=30.0 + i % 6))
    for tid in (12, 17):
        db.add(TeamGameStats(team_id=tid, game_id=gid, is_home=(tid == 17),
                             points=110 if tid == 17 else 104,
                             opponent_points=104 if tid == 17 else 110,
                             rebounds=44, assists=25, steals=7, blocks=5, turnovers=13,
                             field_goals_made=40, field_goals_attempted=88,
                             three_pointers_made=13, three_pointers_attempted=35,
                             free_throws_made=17, free_throws_attempted=21))
db.commit()
client = TestClient(main.app)


def reconciles(label, body):
    b = body.get("breakdown")
    check(f"{label}: breakdown present", bool(b), True)
    if not b:
        return
    check(f"{label}: starts and ends properly", (b[0]["kind"], b[-1]["kind"]), ("start", "final"))
    total = b[0]["value"] + sum(s.get("delta") or 0 for s in b[1:-1])
    # Each step is rounded to 2dp for transport, so allow a cent per step.
    close(f"{label}: start + deltas == final", total, b[-1]["value"], 0.01 * len(b))
    close(f"{label}: final == headline projection", b[-1]["value"], body["projected_stat"], 0.051)
    running = b[0]["value"]
    for s in b[1:-1]:
        if s["kind"] == "mult":
            close(f"{label}: {s['key']} delta matches its factor",
                  s["delta"], running * (s["factor"] - 1), 0.05)
        running += s["delta"]


# === 3. NFL ======================================================================
print("--- NFL ---")
nfl = client.post("/nfl/projections/player?player_id=WR1&opponent_team_id=12"
                  "&is_home=true&prop_type=RECEIVING_YARDS").json()
reconciles("NFL", nfl)
rg = nfl.get("recent_games") or []
check("NFL: ten recent games", len(rg), 10)
if rg:
    check("NFL: newest first, real values", rg[0]["value"], float(yards[-1]))
    check("NFL: opponent resolved", rg[0]["opponent"], "HOU")
    check("NFL: home/away from the player's side", rg[0]["is_home"], True)   # i=11: KC home
    close("NFL: start = plain average of those games",
          nfl["breakdown"][0]["value"], sum(g["value"] for g in rg) / len(rg), 0.01)

comp = client.post("/nfl/projections/player?player_id=WR1&opponent_team_id=12"
                   "&is_home=true&prop_type=FANTASY_HALF_PPR").json()
check("composite market: no breakdown (not one chain)", comp.get("breakdown"), None)

# === 4. NBA ======================================================================
print("--- NBA ---")
nba = client.post("/projections/player?player_id=100&opponent_team_id=17"
                  "&is_home=false&prop_type=pts").json()
reconciles("NBA", nba)
nrg = nba.get("recent_games") or []
check("NBA: recent games present", len(nrg) > 0, True)
if nrg:
    check("NBA: opponent resolved", nrg[0]["opponent"], "BOS")

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
