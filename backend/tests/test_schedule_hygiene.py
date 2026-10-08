"""
Games that shouldn't be listed: MLB "if necessary" games after a series ends,
undecided playoff slots ("NL Low Seed"), cancelled games - and on Home,
finished games still waiting on their result.
"""
import os
import sys
import types
from datetime import datetime, timedelta, timezone

DB = "/tmp/fieldday_hygiene.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402,F401
from core import clock  # noqa: E402
from database import mlb_seeder  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines import engine as gl  # noqa: E402
from gamelines.models import LeagueGame  # noqa: E402
from hub import home  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
T = clock.sports_today()
NYY = {"id": 147, "name": "New York Yankees", "abbreviation": "NYY"}
TB = {"id": 139, "name": "Tampa Bay Rays", "abbreviation": "TB"}
LOW = {"id": 9001, "name": "NL Low Seed"}
HIGH = {"id": 9002, "name": "NL High Seed"}


def game(pk, d, home, away, state="Scheduled", abstract="Preview", hs=None, as_=None):
    return {"gamePk": pk, "gameType": "D", "season": str(T.year), "gameDate": f"{d.isoformat()}T23:05:00Z",
            "officialDate": d.isoformat(), "status": {"abstractGameState": abstract, "detailedState": state},
            "teams": {"home": {"team": home, **({"score": hs} if hs is not None else {})},
                      "away": {"team": away, **({"score": as_} if as_ is not None else {})}}}


class FakeMLB:
    def __init__(self, games):
        self.games = games

    def get(self, path, **params):
        if path == "/api/v1/schedule":
            return {"dates": [{"games": self.games}]}
        if path.endswith("/boxscore"):
            return {"teams": {"home": {"players": {}}, "away": {"players": {}}}}
        raise AssertionError(path)


d1, d2, d3 = T + timedelta(days=1), T + timedelta(days=2), T + timedelta(days=3)
first = [game(1, d1, NYY, TB), game(2, d2, NYY, TB), game(3, d3, LOW, HIGH)]
mlb_seeder.seed(db, FakeMLB(first), T - timedelta(days=1), T + timedelta(days=5), log=lambda *_: None)
check("an undecided playoff slot is never stored", db.query(LeagueGame).filter_by(league="mlb", ext_id="3").count(), 0)
check("both real games listed", [g["game_id"] for g in gl.schedule(db, "mlb")],
      [db.query(LeagueGame).filter_by(ext_id=x).one().id for x in ("1", "2")])

# The series ends in game 1: game 2 comes back cancelled, then drops off the schedule entirely.
second = [game(1, d1, NYY, TB, "Final", "Final", 5, 2), game(2, d2, NYY, TB, "Cancelled", "Final")]
mlb_seeder.seed(db, FakeMLB(second), T - timedelta(days=1), T + timedelta(days=5), log=lambda *_: None)
check("cancelled 'if necessary' game hidden", [g["home_score"] for g in gl.schedule(db, "mlb")], [5])
mlb_seeder.seed(db, FakeMLB([game(1, d1, NYY, TB, "Final", "Final", 5, 2)]), T - timedelta(days=1),
               T + timedelta(days=5), log=lambda *_: None)
g2 = db.query(LeagueGame).filter_by(ext_id="2").one()
check("a game the schedule stopped listing is marked removed", ((g2.extra or {}).get("status"), gl.is_void(g2)),
      ("Removed", True))

# --- Home: finished-but-unscored games only fill a near-empty section ----------------------------
now = datetime.now(timezone.utc)
iso = lambda dt: dt.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
check("6h past kickoff, no score: awaiting result", home._awaiting_result({"start_at": iso(now - timedelta(hours=6))}, now, T), True)
check("1h in: in progress, still listed", home._awaiting_result({"start_at": iso(now - timedelta(hours=1))}, now, T), False)
check("tomorrow: upcoming", home._awaiting_result({"start_at": iso(now + timedelta(days=1))}, now, T), False)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
