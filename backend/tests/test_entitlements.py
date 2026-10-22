"""Field Pass entitlements, comped accounts and admin grants (launch step 10)."""
import os
import sys
import types
from datetime import datetime, timedelta, timezone

DB = "/tmp/fieldday_entitlements.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["ADMIN_UIDS"] = "uid-admin, uid-other-admin"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from billing import entitlements, grants  # noqa: E402
from billing.models import AuditLog, EntitlementGrant, Subscription  # noqa: E402
from core import account  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from fastapi import Depends  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
NOW = datetime.now(timezone.utc)
db.add_all([User(id=1, email="daniel@x", firebase_uid="uid-admin"),
            User(id=2, email="tester@x", username="tester", firebase_uid="uid-tester"),
            User(id=3, email="payer@x", firebase_uid="uid-payer"),
            User(id=4, email="free@x", firebase_uid="uid-free")])
db.commit()
U = lambda i: db.query(User).get(i)  # noqa: E731
ent = lambda i: entitlements.get_entitlements(db, U(i))  # noqa: E731

# --- the decision ------------------------------------------------------------------------------
check("nobody has Field Pass to start; admins come from ADMIN_UIDS",
      ([ent(i)["plan"] for i in (1, 2, 3, 4)], ent(1)["is_admin"], ent(2)["is_admin"]),
      (["free"] * 4, True, False))

g = grants.grant(db, U(2), "tester", months=12, reason="founding tester")
e = ent(2)
check("a grant gives Field Pass, marked comped, with an end date ~12 months out",
      (e["plan"], e["source"], e["comped"], 360 <= (datetime.fromisoformat(e["expires_at"]) - NOW).days <= 370),
      ("field_pass", "tester", True, True))

db.add(Subscription(user_id=3, provider="stripe", subscription_id="sub_1", status="active",
                    current_period_end=NOW + timedelta(days=20)))
db.commit()
e = ent(3)
check("a paid subscription gives Field Pass and is NOT comped", (e["plan"], e["source"], e["comped"], e["renews"]),
      ("field_pass", "subscription", False, True))

grants.grant(db, U(3), "promo", months=3)
check("paid wins over a grant, so revenue counts stay honest", (ent(3)["source"], ent(3)["comped"]), ("subscription", False))

sub = db.query(Subscription).filter_by(subscription_id="sub_1").one()
sub.current_period_end = NOW - timedelta(days=1)
db.commit()
check("an expired subscription falls back to the grant", ent(3)["source"], "promo")
sub.status, sub.current_period_end = "canceled", NOW + timedelta(days=5)
db.commit()
check("a canceled subscription doesn't count", ent(3)["source"], "promo")

old = EntitlementGrant(user_id=4, source="comp", starts_at=NOW - timedelta(days=60), expires_at=NOW - timedelta(days=1))
later = EntitlementGrant(user_id=4, source="comp", starts_at=NOW + timedelta(days=5))
db.add_all([old, later])
db.commit()
check("expired and not-yet-started grants don't count", ent(4)["plan"], "free")

grants.revoke(db, g.id, reason="left the group")
check("revoking ends it", ent(2)["plan"], "free")
try:
    grants.revoke(db, g.id)
    check("revoking twice is refused", "no error", "error")
except grants.GrantError:
    check("revoking twice is refused", "error", "error")
try:
    grants.grant(db, U(4), "gift")
    check("unknown source refused", "no error", "error")
except grants.GrantError:
    check("unknown source refused", "error", "error")

check("every grant and revoke is in the audit log",
      sorted(a.action for a in db.query(AuditLog)), ["grant", "grant", "revoke"])

# --- endpoints ---------------------------------------------------------------------------------
who = {"id": 4}
main.app.dependency_overrides[main.get_current_user] = lambda s=Depends(main.get_db): s.query(User).get(who["id"])
client = TestClient(main.app)

check("/me/entitlements for a free user", client.get("/me/entitlements").json()["plan"], "free")
check("non-admins can't use admin endpoints",
      (client.get("/admin/grants").status_code, client.post("/admin/grants", json={"email": "free@x"}).status_code),
      (403, 403))

who["id"] = 1
r = client.post("/admin/grants", json={"email": "FREE@x", "source": "comp", "months": 6, "reason": "friend"})
check("admin grants by email (case-insensitive), recorded with the admin as granter",
      (r.status_code, r.json()["source"], r.json()["granted_by"]), (200, "comp", 1))
check("unknown email: 404 with a hint", client.post("/admin/grants", json={"email": "nobody@x"}).status_code, 404)
check("bad months refused", client.post("/admin/grants", json={"email": "free@x", "months": 500}).status_code, 400)
who["id"] = 4
check("the grantee now sees Field Pass", client.get("/me/entitlements").json()["plan"], "field_pass")
who["id"] = 1
gid = r.json()["id"]
check("admin revokes", client.post(f"/admin/grants/{gid}/revoke", json={"reason": "test"}).json()["revoked_at"] is not None,
      True)
listing = client.get("/admin/grants?email=free@x").json()
check("admin list filtered by email", {x["email"] for x in listing}, {"free@x"})
audit = client.get("/admin/audit").json()
check("audit shows the admin's actions, newest first", [a["action"] for a in audit[:2]], ["revoke", "grant"])

# --- display settings (23d / 23e) -------------------------------------------------------------
who["id"] = 4
check("default picks view is the calendar; no dev mode for a non-admin",
      (client.get("/me/settings").json()["default_picks_view"], client.get("/me/settings").json()["can_use_dev_mode"]),
      ("calendar", False))
check("the toggle saves the preference server-side",
      client.patch("/me/settings", json={"default_picks_view": "list"}).json()["default_picks_view"], "list")
check("bad values and unknown keys refused",
      (client.patch("/me/settings", json={"default_picks_view": "grid"}).status_code,
       client.patch("/me/settings", json={"theme": "x"}).status_code), (400, 400))
check("a non-admin can't turn on dev mode", client.patch("/me/settings", json={"dev_mode": True}).status_code, 403)
who["id"] = 1
check("an admin can", client.patch("/me/settings", json={"dev_mode": True}).json()["dev_mode"], True)

# --- the dependency for gated endpoints ---------------------------------------------------------
gate = entitlements.require_field_pass_dependency(main.get_db, main.get_current_user)
from fastapi import FastAPI  # noqa: E402
mini = FastAPI()
mini.dependency_overrides = main.app.dependency_overrides


@mini.get("/gated")
def gated(user=Depends(gate)):
    return {"ok": True}


mc = TestClient(mini)
who["id"] = 4
check("gated endpoint: free user gets 403", mc.get("/gated").status_code, 403)
who["id"] = 3
check("gated endpoint: Field Pass user gets in", mc.get("/gated").status_code, 200)

# --- account deletion removes Field Pass records, keeps the audit trail -----------------------------
n_audit = db.query(AuditLog).count()
account.delete(db, U(3))
db.expire_all()
check("deleting an account removes its grants and subscriptions",
      (db.query(EntitlementGrant).filter_by(user_id=3).count(), db.query(Subscription).filter_by(user_id=3).count()),
      (0, 0))
check("the audit log keeps its rows", db.query(AuditLog).count(), n_audit)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
