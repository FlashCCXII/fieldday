"""core/results_due.py: which leagues have games that should be over and still have no score."""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_results_due.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402,F401  (registers every model)
from basketball.models import Game  # noqa: E402
from core import results_due  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame  # noqa: E402
from gamelines.models import LeagueGame  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# 2 Dec 2026, 05:30 UTC = 00:30 ET: last night's NBA games are over, a late West Coast one isn't.
NOW = datetime(2026, 12, 2, 5, 30, tzinfo=timezone.utc)
TODAY = date(2026, 12, 2)
YDAY = date(2026, 12, 1)
Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([
    Game(id=1, game_date=YDAY, start_time=datetime(2026, 12, 2, 0, 30)),        # 7:30pm ET tip: over
    Game(id=2, game_date=YDAY, start_time=datetime(2026, 12, 2, 3, 30)),        # 10:30pm ET tip: still on
])
db.commit()
check("NBA: a game that's over and unscored is due", results_due.due(db, NOW), {"nba"})
db.get(Game, 1).home_team_score, db.get(Game, 1).away_team_score = 110, 104
db.commit()
check("...and nothing once it's scored (the late game isn't over yet)", results_due.due(db, NOW), set())
check("the late game is due a few hours on", results_due.due(db, NOW + timedelta(hours=2)), {"nba"})
db.get(Game, 2).home_team_score = 99
db.commit()

db.add_all([
    LeagueGame(id=10, league="laliga", ext_id="s1", season=2026, game_date=YDAY,
               start_time=datetime(2026, 12, 1, 20, 0), home_team_id=1, away_team_id=2),
    LeagueGame(id=11, league="nhl", ext_id="h1", season=2026, game_date=TODAY - timedelta(days=6),
               start_time=datetime(2026, 11, 27, 0, 0), home_team_id=3, away_team_id=4),   # postponed, long ago
])
db.commit()
check("soccer rides the EPL job (one run loads every competition)", results_due.due(db, NOW), {"epl"})
check("a game older than the lookback stops asking", "nhl" in results_due.due(db, NOW), False)
db.get(LeagueGame, 10).home_score = 1
db.add(NFLGame(id=1, game_id_str="2026_13_KC_LAR", season=2026, week=13, game_date=date(2026, 11, 30), kickoff_time="20:15",
               home_team_abbr="LAR", away_team_abbr="KC"))
db.commit()
check("NFL: an Eastern kickoff string, over and unscored", results_due.due(db, NOW), {"nfl"})
check("a game with no start time waits for its day to pass",
      (results_due.over("nhl", None, TODAY, TODAY, NOW), results_due.over("nhl", None, YDAY, TODAY, NOW)), (False, True))
w = results_due.waiting(db, NOW)
check("waiting: how many, and since when the first should have finished",
      (w["nfl"]["games"], w["nfl"]["since"].isoformat()), (1, "2026-12-01T04:45:00+00:00"))

# GET /status: per league, cached
from fastapi.testclient import TestClient  # noqa: E402
main._STATUS["value"] = None
st = TestClient(main.app).get("/status").json()
check("/status lists every live league", set(st["leagues"]) >= {"nba", "nfl", "nhl", "epl"}, True)
check("/status shape", sorted(st["leagues"]["nba"]), ["lines_updated_at", "results_due_since", "results_waiting"])
db.close()

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
