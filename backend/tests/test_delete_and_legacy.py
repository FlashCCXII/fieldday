"""
Soft delete (leg, slip, undo), singles get a slip id, and the one-off
legacy cleanup (database/cleanup_legacy_bets.py) - backfill and delete.
"""
import os
import sys
import types
from datetime import datetime, timedelta

DB = "/tmp/fieldday_delete.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core.models import Bet, BetDirection, BetStatus, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLTeam  # noqa: E402
from database import cleanup_legacy_bets as cleanup  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([User(id=1, email="a@x.com", age_confirmed_at=datetime(2026, 1, 1)), NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
            NFLTeam(id=2, team_abbr="BUF", team_name="Bills")])
db.commit()
main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)

leg = dict(sport="FOOTBALL", prop_type="TEAM_POINTS", line=24.5, direction="OVER", is_home=True,
           opponent_team_id=2, nfl_team_id=1)
single = client.post("/bets", json=leg).json()
check("a single now gets its own slip id", bool(single["slip_id"]), True)
slip = client.post("/bets/batch", json={"bets": [leg, {**leg, "line": 20.5}]}).json()
sid = slip[0]["slip_id"]

r = client.delete(f"/bets/{single['id']}").json()
check("delete is soft and reports ids", r["deleted"], [single["id"]])
check("hidden from history", single["id"] in [b["id"] for b in client.get("/bets/me").json()], False)
check("row kept", db.query(Bet).get(single["id"]) is not None, True)
client.post("/bets/restore", json={"ids": [single["id"]]})
check("undo brings it back", single["id"] in [b["id"] for b in client.get("/bets/me").json()], True)

r = client.delete(f"/bets/slips/{sid}").json()
check("slip delete removes every leg", sorted(r["deleted"]), sorted(b["id"] for b in slip))
check("slip gone from slips view", sid in [x["slip_id"] for x in client.get("/bets/me/slips").json()], False)
check("deleting again 404s", client.delete(f"/bets/slips/{sid}").status_code, 404)

# --- legacy cleanup ---------------------------------------------------------------
t0 = datetime(2026, 9, 10, 18, 0, 0, 123456)
def legacy(created, user=1):
    b = Bet(user_id=user, sport=Sport.FOOTBALL, prop_type="TEAM_POINTS", line=21.5,
            direction=BetDirection.OVER, status=BetStatus.PENDING, is_home=True, opponent_team_id=2,
            nfl_team_id=1, created_at=created)
    db.add(b)
    return b
a1, a2, a3 = legacy(t0), legacy(t0), legacy(t0)            # one request -> one transaction timestamp
s1 = legacy(t0 + timedelta(seconds=40))                    # a separate single
db.commit()
cleanup.main([])                                           # dry run
check("dry run changes nothing", db.query(Bet).filter(Bet.slip_id.is_(None)).count(), 4)
cleanup.main(["--mode", "backfill", "--apply"])
db.expire_all()
ids = {b.id: b.slip_id for b in db.query(Bet).filter(Bet.id.in_([a1.id, a2.id, a3.id, s1.id]))}
check("same-transaction legs become one slip", len({ids[a1.id], ids[a2.id], ids[a3.id]}), 1)
check("the separate bet is its own slip", ids[s1.id] != ids[a1.id] and ids[s1.id] is not None, True)

d1 = legacy(t0 + timedelta(minutes=5))
db.commit()
cleanup.main(["--mode", "delete", "--apply"])
db.expire_all()
check("delete mode soft-deletes the legacy bet", db.query(Bet).get(d1.id).deleted_at is not None, True)
check("and leaves slipped bets alone", db.query(Bet).get(a1.id).deleted_at, None)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
