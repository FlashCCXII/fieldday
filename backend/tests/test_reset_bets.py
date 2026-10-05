"""database/reset_bets_before.py: dry run, confirmation, hard delete before the cut-off only."""
import os
import sys
import types
from datetime import datetime, timezone

DB = "/tmp/fieldday_reset.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from core.models import Bet, BetDirection, BetStatus, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database import reset_bets_before as reset  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([User(id=1, email="a@x"), User(id=2, email="b@x")])
for i, (u, when) in enumerate([(1, datetime(2026, 9, 10, 12, tzinfo=timezone.utc)),
                               (2, datetime(2026, 10, 2, 23, tzinfo=timezone.utc)),   # 7pm ET Oct 2 -> goes
                               (1, datetime(2026, 10, 3, 5, tzinfo=timezone.utc)),    # 1am ET Oct 3 -> stays
                               (2, datetime(2026, 10, 4, 12, tzinfo=timezone.utc))], 1):
    db.add(Bet(id=i, user_id=u, sport=Sport.FOOTBALL, prop_type="RECEPTIONS", line=4.5,
               direction=BetDirection.OVER, status=BetStatus.PENDING, is_home=True, opponent_team_id=2, created_at=when))
db.commit()

reset.main([], session_factory=SessionLocal)
check("dry run deletes nothing", db.query(Bet).count(), 4)
reset.main(["--apply"], session_factory=SessionLocal, confirm=lambda _: "no")
check("unconfirmed deletes nothing", db.query(Bet).count(), 4)
reset.main(["--apply"], session_factory=SessionLocal, confirm=lambda _: "DELETE")
db.expire_all()
check("only bets before Oct 3 (Eastern) are gone", sorted(b.id for b in db.query(Bet)), [3, 4])

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
