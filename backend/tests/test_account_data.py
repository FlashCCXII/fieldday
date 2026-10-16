"""Export and delete your account (launch step 6, promised in the Privacy Policy)."""
import os
import sys
import types
from datetime import datetime

DB = "/tmp/fieldday_account.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from core.models import Bet, BetDirection, BetStatus, Follow, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from fastapi import Depends  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([
    User(id=1, email="me@x", username="me", hashed_password="secret-hash", avatar=b"\x89PNG", avatar_type="image/png",
         age_confirmed_at=datetime(2026, 10, 15)),
    User(id=2, email="pal@x", username="pal"),
    Follow(follower_id=1, followee_id=2), Follow(follower_id=2, followee_id=1),
    Bet(user_id=1, sport=Sport.FOOTBALL, prop_type="RECEIVING_YARDS", line=45.5, direction=BetDirection.OVER,
        status=BetStatus.WON),
    Bet(user_id=2, sport=Sport.FOOTBALL, prop_type="RUSHING_YARDS", line=60.5, direction=BetDirection.UNDER,
        status=BetStatus.PENDING),
])
db.commit()
main.app.dependency_overrides[main.get_current_user] = lambda s=Depends(main.get_db): s.query(User).get(1)
client = TestClient(main.app)

r = client.get("/me/export")
data = r.json()
check("export downloads as a file", r.headers.get("content-disposition"), 'attachment; filename="fieldday-data.json"')
check("account details, no password hash or image bytes",
      (data["account"]["email"], "hashed_password" in data["account"], "avatar" in data["account"], data["account"]["has_avatar"]),
      ("me@x", False, False, True))
check("follows by username", (data["following"], data["followers"]), (["pal"], ["pal"]))
check("only your bets, enums as text",
      [(b["prop_type"], b["direction"], b["status"]) for b in data["bets"]], [("RECEIVING_YARDS", "OVER", "WON")])

r = client.delete("/me")
check("delete reports what went", r.json(), {"deleted": True, "bets": 1, "follows": 2})
db.expire_all()
check("your row is gone", db.query(User).get(1), None)
check("your bets and both follow directions are gone",
      (db.query(Bet).filter(Bet.user_id == 1).count(), db.query(Follow).count()), (0, 0))
check("other people's data is untouched", (db.query(User).get(2).username, db.query(Bet).count()), ("pal", 1))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
