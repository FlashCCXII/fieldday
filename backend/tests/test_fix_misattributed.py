"""database/fix_misattributed_bets.py: clear (excluded from stats) or move pre-fix bets."""
import os
import sys
import types
from datetime import datetime

DB = "/tmp/fieldday_misattr.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from core import social  # noqa: E402
from core.models import Bet, BetDirection, BetStatus, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database import fix_misattributed_bets as fix  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([User(id=1, email="shared@x.com", username="first"), User(id=2, email="friend@x.com", username="friend")])
def bet(i, user, when, status="LOST"):
    db.add(Bet(id=i, user_id=user, sport=Sport.FOOTBALL, prop_type="RECEIVING_YARDS", line=50.5,
               direction=BetDirection.OVER, status=BetStatus[status], is_home=True, opponent_team_id=2,
               created_at=when, settled_at=when, slip_id=f"s{i}"))
for i in range(1, 6):
    bet(i, 1, datetime(2026, 9, 15, 12, i))          # pre-fix, mixed owners
bet(10, 1, datetime(2026, 10, 1, 12, 0), "WON")     # after the fix: really his
db.commit()

fix.main(["--user", "shared@x.com", "--clear", "--keep", "2"], session_factory=SessionLocal)
db.expire_all()
check("dry run changes nothing", db.query(Bet).filter(Bet.deleted_at.isnot(None)).count(), 0)
fix.main(["--move", "3", "--to", "friend", "--apply"], session_factory=SessionLocal)
fix.main(["--user", "first", "--clear", "--keep", "2", "--apply"], session_factory=SessionLocal)
db.expire_all()
check("moved bet now belongs to the friend", db.query(Bet).get(3).user_id, 2)
check("pre-fix bets cleared except the kept one",
      sorted(b.id for b in db.query(Bet).filter(Bet.user_id == 1, Bet.deleted_at.is_(None))), [2, 10])
check("cleared bets don't count in public stats",
      social.profile_stats(db, 1)["all_time"], {"won": 1, "lost": 1, "push": 0, "win_rate": 50})

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
