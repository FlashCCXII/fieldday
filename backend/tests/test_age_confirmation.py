"""Accounts are 18+ (launch step 5): confirmed once, recorded, required to track bets."""
import os
import sys
import types

DB = "/tmp/fieldday_age.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from core import age  # noqa: E402
from core.models import Bet, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add(User(id=1, email="new@x"))
db.commit()
from fastapi import Depends  # noqa: E402


def me():
    db.expire_all()                     # read what the request's session committed
    return db.query(User).get(1)


# As in production: the signed-in user comes from the request's own session.
main.app.dependency_overrides[main.get_current_user] = lambda s=Depends(main.get_db): s.query(User).get(1)
client = TestClient(main.app)

check("the minimum is 18", age.MIN_AGE, 18)
prof = client.get("/me/profile").json()
check("profile says not confirmed yet", (prof["age_confirmed"], prof["min_age"]), (False, 18))

bet = {"sport": "FOOTBALL", "prop_type": "RECEIVING_YARDS", "line": 45.5, "direction": "OVER",
       "nfl_player_id": "wr1", "opponent_team_id": 2, "is_home": True}
r = client.post("/bets", json=bet)
check("tracking a bet before confirming: 403 with the reason", (r.status_code, r.json()["detail"]),
      (403, "Confirm you're 18 or older to track bets."))
r = client.post("/bets/batch", json={"bets": [bet]})
check("batch too", r.status_code, 403)
check("nothing was written", db.query(Bet).count(), 0)

r = client.post("/me/age-confirmation", json={"confirmed": False})
check("declining is refused, nothing recorded", (r.status_code, me().age_confirmed_at), (400, None))

r = client.post("/me/age-confirmation", json={"confirmed": True})
first = me().age_confirmed_at
check("confirming records the time", (r.status_code, first is not None), (200, True))
client.post("/me/age-confirmation", json={"confirmed": True})
check("confirming again keeps the first time", me().age_confirmed_at, first)
check("profile now confirmed", client.get("/me/profile").json()["age_confirmed"], True)
check("bets past the age check now (any later 4xx is the bet itself)", client.post("/bets", json=bet).status_code != 403, True)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
