"""
League registry and league-generic bet references.

The failure this guards against has already happened once: code that branched
on SPORT with an `else` sent one league's bets to another league's tables
(NBA team names on NFL bets). College football is sport FOOTBALL too, so every
`if sport == FOOTBALL ... else` becomes the same bug the day CFB lands. The
fix is keying on LEAGUE, and these tests pin that:

  1. The registry: live vs planned, season windows that wrap the new year.
  2. Every bet gets league/game_ref/subject_* on write, and old rows get them
     from the migration backfill.
  3. A bet on a league with no settler/tables is left alone, never routed to
     the NFL code because it shares a sport.
  4. The API only accepts and lists live leagues.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta

DB = "/tmp/fieldday_leagues.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from sqlalchemy import text  # noqa: E402

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core import leagues  # noqa: E402
from core.bet_resolution import SETTLERS, resolve_bet  # noqa: E402
from core.bet_linking import MATCHERS  # noqa: E402
from core.models import Bet, BetDirection, BetStatus, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import engine, SessionLocal  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# === 1. Registry =================================================================
print("--- registry ---")
check("live leagues", [lg.id for lg in leagues.live()],
      ["nfl", "cfb", "nba", "wnba", "mlb", "nhl", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl"])
check("planned leagues are declared", {"worldcup", "euro"} <= set(leagues.LEAGUES), True)
check("planned leagues aren't live", any(leagues.is_live(x) for x in ("worldcup", "euro")), False)
nfl = leagues.get("nfl")
check("NFL in season in January (window wraps the year)", nfl.in_season(date(2027, 1, 10)), True)
check("NFL out of season in July", nfl.in_season(date(2026, 7, 1)), False)
check("MLB in season in October", leagues.get("mlb").in_season(date(2026, 10, 20)), True)
check("legacy sport map", leagues.LEGACY_SPORT_TO_LEAGUE,
      {Sport.FOOTBALL: "nfl", Sport.BASKETBALL: "nba"})
check("every live league can settle", all(lg.id in SETTLERS for lg in leagues.live()), True)
check("every live league can link", all(lg.id in MATCHERS for lg in leagues.live()), True)
check("CFB shares a sport with NFL but has its own odds key",
      (leagues.get("cfb").sport, leagues.get("cfb").odds_key),
      ("football", "americanfootball_ncaaf"))

# === 2. Generic refs on write, and backfill ======================================
print("--- generic refs ---")
Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = date.today()
db.add_all([
    User(id=1, email="t@example.com", age_confirmed_at=datetime(2026, 1, 1)),
    NFLTeam(id=12, team_abbr="HOU", team_name="Texans"),
    NFLTeam(id=17, team_abbr="KC", team_name="Chiefs"),
    NFLPlayer(id="WR1", display_name="Test Receiver", position="WR", team_abbr="KC"),
    NFLGame(id=555, game_id_str="g", season=2026, week=4, game_date=TODAY + timedelta(days=2),
            home_team_abbr="HOU", away_team_abbr="KC"),
])
db.commit()

common = dict(user_id=1, prop_type="RECEIVING_YARDS", line=60.5,
              direction=BetDirection.OVER, status=BetStatus.PENDING, is_home=False,
              opponent_team_id=12)
nfl_bet = Bet(sport=Sport.FOOTBALL, nfl_player_id="WR1", nfl_game_id=555, **common)
nba_team = Bet(sport=Sport.BASKETBALL, basketball_team_id=17, **{**common, "prop_type": "TEAM_POINTS"})
db.add_all([nfl_bet, nba_team])
db.commit()
check("NFL bet: league", nfl_bet.league, "nfl")
check("NFL bet: game_ref", nfl_bet.game_ref, "555")
check("NFL bet: subject", (nfl_bet.subject_kind, nfl_bet.subject_ref), ("player", "WR1"))
check("NBA team bet: subject", (nba_team.league, nba_team.subject_kind, nba_team.subject_ref),
      ("nba", "team", "17"))
check("NBA team bet: no game yet", nba_team.game_ref, None)

nba_team.basketball_game_id = 901
db.commit()
check("an update keeps game_ref in step", nba_team.game_ref, "901")

# An old row, written before these columns existed: raw SQL bypasses the hook.
with engine.begin() as conn:
    conn.execute(text(
        "INSERT INTO bets (user_id, sport, prop_type, line, direction, status, is_home, "
        "opponent_team_id, nfl_team_id, nfl_game_id) VALUES "
        "(1, 'FOOTBALL', 'TEAM_POINTS', 24.5, 'OVER', 'PENDING', 1, 12, 17, 555)"))
old_id = db.execute(text("SELECT max(id) FROM bets")).scalar()
check("old row starts without a league",
      db.execute(text(f"SELECT league FROM bets WHERE id={old_id}")).scalar(), None)
import io, contextlib  # noqa: E402,E401
with contextlib.redirect_stdout(io.StringIO()):
    run_migrations(engine)       # SQLite rejects the ALTERs; the backfills still run
row = db.execute(text(f"SELECT league, game_ref, subject_kind, subject_ref FROM bets WHERE id={old_id}")).one()
check("backfill fills an old row", tuple(row), ("nfl", "555", "team", "17"))

# === 3. A league with no settler is never routed to NFL ============================
print("--- no fall-through ---")
# A football league with no settler, tables or engine at all (not in the
# registry). CFB itself now has all three (tests/test_cfb_api.py covers it);
# this pins what happens to a league that has none: it's left alone, never
# routed to the NFL code because it shares a sport.
cfb_bet = Bet(sport=Sport.FOOTBALL, league="xfl", subject_kind="team", subject_ref="333",
              game_ref="7777", **{**common, "prop_type": "TEAM_POINTS"})
db.add(cfb_bet)
db.commit()
check("the hook leaves a non-legacy league alone",
      (cfb_bet.league, cfb_bet.subject_ref, cfb_bet.nfl_team_id), ("xfl", "333", None))
verdict = resolve_bet(db, cfb_bet)
check("resolution declines rather than using NFL tables",
      (verdict.status, "isn't available" in verdict.reason), (None, True))
out = main.serialize_bet(db, cfb_bet)
check("serialisation doesn't name it from NFL tables",
      (out.league, out.team_name, out.opponent_name), ("xfl", None, None))

# === 4. API ======================================================================
print("--- API ---")
main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)
r = client.get("/leagues")
check("/leagues lists live leagues only", [x["id"] for x in r.json()],
      ["nfl", "cfb", "nba", "wnba", "mlb", "nhl", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl"])
check("/leagues carries the switcher label and sport",
      [(x["short_name"], x["sport"]) for x in r.json()][:4],
      [("NFL", "football"), ("CFB", "football"), ("NBA", "basketball"), ("WNBA", "basketball")])
r = client.get("/schedule?league=worldcup")
check("a planned league is a 400", r.status_code, 400)
check("the error lists what IS served", "'nfl'" in r.json()["detail"] and "'nba'" in r.json()["detail"], True)
payload = dict(sport="FOOTBALL", prop_type="SPREAD", line=3.5, direction="OVER",
               is_home=True, opponent_team_id=12, league="worldcup",
               subject_kind="team", subject_ref="333")
r = client.post("/bets", json=payload)
check("bets on a planned league are refused", r.status_code, 400)
r = client.post("/bets", json={**payload, "league": "nba", "nfl_team_id": 17})
check("a league that contradicts the sport is refused", r.status_code, 400)
r = client.post("/bets", json={**{k: v for k, v in payload.items()
                                  if k not in ("league", "subject_kind", "subject_ref")},
                               "prop_type": "TEAM_POINTS", "nfl_team_id": 17})
check("a plain NFL bet still works", r.status_code, 200)
check("and comes back with its league", r.json().get("league"), "nfl")
me = client.get("/bets/me").json()
check("history carries league on every bet", all(b.get("league") for b in me), True)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
