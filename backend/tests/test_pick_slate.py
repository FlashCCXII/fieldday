"""Top Picks' slate for the generic leagues (main._gamelines_top_picks): the first two days with games still to start."""
import os
import sys
import types
from datetime import datetime, timedelta, timezone

DB = "/tmp/fieldday_pick_slate.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


now = datetime.now(timezone.utc).replace(microsecond=0)
today = now.date()


def game(gid, day_offset, start_offset_h, scored=False):
    start = now + timedelta(hours=start_offset_h)
    return types.SimpleNamespace(game_id=gid, game_date=today + timedelta(days=day_offset),
                                 home_score=3 if scored else None, start_at=start.isoformat().replace("+00:00", "Z"))


# NHL on the evening of 1 Dec 2026: yesterday's games not yet settled, tonight's in progress.
schedule = [game(1, -1, -26), game(2, 0, -2), game(3, 1, 20), game(4, 2, 44), game(5, 3, 68), game(6, -2, -50, scored=True)]
visited = []


def roster(db, league, game_id):
    visited.append(game_id)
    raise HTTPException(404, "not needed here")


real = main.get_schedule, main._gamelines_roster
main.get_schedule = lambda league, days, db: schedule
main._gamelines_roster = roster
Base.metadata.create_all(engine)
db = SessionLocal()
main._gamelines_top_picks(db, "nhl", 8, 25, None)
check("the slate is the next two days with games still to start", sorted(visited), [3, 4])
visited.clear()
main._gamelines_top_picks(db, "nhl", 8, 25, 2)
check("one game asked for by id is still that game (it has started, so no picks)", visited, [])
main.get_schedule, main._gamelines_roster = real
db.close()

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
