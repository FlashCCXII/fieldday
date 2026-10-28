"""Stripe for Field Pass: Checkout, sync, portal, signed webhooks, cancel on delete. No network - a fake client."""
import hashlib
import hmac
import json
import os
import sys
import time
import types
from datetime import datetime, timezone

DB = "/tmp/fieldday_stripe.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["STRIPE_SECRET_KEY"] = "sk_test_fake"
os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_test_secret"
os.environ["CANONICAL_HOST"] = "www.fielddayplays.com"
for k in ("STRIPE_PRICE_MONTHLY", "STRIPE_PRICE_YEARLY", "PUBLIC_SITE_URL", "STRIPE_AUTOMATIC_TAX"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from billing import entitlements, stripe_billing as sb  # noqa: E402
from billing.models import AuditLog, Subscription  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([User(id=1, email="buyer@x", firebase_uid="uid-1"), User(id=2, email="other@x", firebase_uid="uid-2")])
db.commit()
U = lambda i: db.query(User).get(i)  # noqa: E731
END = int(time.time()) + 30 * 86400
MONTH = sb.TEST_PRICES["month"]


def sub_obj(sid="sub_A", status="active", uid="1", price=MONTH, cancel=False, new_api=True):
    item = {"price": {"id": price, "recurring": {"interval": "month" if price == MONTH else "year"}}}
    s = {"id": sid, "status": status, "customer": "cus_A", "metadata": {"user_id": uid, "plan": "field_pass"},
         "cancel_at_period_end": cancel, "items": {"data": [item]}}
    if new_api:
        item["current_period_end"] = END        # 2025+ API: period on the item
    else:
        s["current_period_end"] = END
    return s


class Obj(dict):
    def to_dict(self):
        return dict(self)


class Fake:
    def __init__(self):
        self.subs, self.created, self.cancelled, self.sessions = {}, [], [], {}
        fake = self
        ns = types.SimpleNamespace
        self.v1 = ns(
            subscriptions=ns(retrieve=lambda sid: Obj(fake.subs[sid]),
                             cancel=lambda sid: fake.cancelled.append(sid) or Obj({"id": sid})),
            checkout=ns(sessions=ns(create=lambda p: fake.created.append(p) or Obj({"url": "https://checkout.stripe.com/c/x"}),
                                    retrieve=lambda sid: Obj(fake.sessions[sid]))),
            billing_portal=ns(sessions=ns(create=lambda p: Obj({"url": f"https://billing.stripe.com/p/{p['customer']}"}))),
        )


fake = Fake()
sb._client = lambda: fake

# --- config -------------------------------------------------------------------------------------
check("test key + no env prices -> the test price ids", sb.prices(), sb.TEST_PRICES)
os.environ["STRIPE_SECRET_KEY"] = "sk_live_fake"
check("live key never falls back to test prices", sb.prices(), {"month": "", "year": ""})
os.environ["STRIPE_SECRET_KEY"] = "sk_test_fake"
check("site url from CANONICAL_HOST", sb.site_url(), "https://www.fielddayplays.com")

# --- checkout -----------------------------------------------------------------------------------
url = sb.checkout_url(db, U(1), "month")
p = fake.created[-1]
check("checkout: Stripe-hosted url back", url.startswith("https://checkout.stripe.com/"), True)
check("checkout: subscription mode, the monthly price, tied to the user",
      (p["mode"], p["line_items"][0]["price"], p["client_reference_id"], p["subscription_data"]["metadata"]["user_id"]),
      ("subscription", MONTH, "1", "1"))
check("checkout: automatic tax on, email prefilled, success returns to Settings with the session id",
      (p["automatic_tax"], p["customer_email"], p["success_url"].endswith("/settings?billing=success&session_id={CHECKOUT_SESSION_ID}")),
      ({"enabled": True}, "buyer@x", True))
try:
    sb.checkout_url(db, U(1), "week")
    check("bad interval refused", False, True)
except sb.BillingError as e:
    check("bad interval refused", e.status, 400)

# --- sync right after checkout -------------------------------------------------------------------
fake.subs["sub_A"] = sub_obj()
fake.sessions["cs_1"] = {"id": "cs_1", "client_reference_id": "1", "subscription": "sub_A"}
fake.sessions["cs_2"] = {"id": "cs_2", "client_reference_id": "1", "subscription": "sub_A"}
try:
    sb.sync_checkout(db, U(2), "cs_2")
    check("someone else's checkout session refused", False, True)
except sb.BillingError as e:
    check("someone else's checkout session refused", e.status, 403)
sb.sync_checkout(db, U(1), "cs_1")
e = entitlements.get_entitlements(db, U(1))
row = db.query(Subscription).filter_by(subscription_id="sub_A").one()
check("sync: Field Pass active, renews, period end read from the ITEM (new API)",
      (e["plan"], e["source"], e["renews"], row.interval, int(row.current_period_end.replace(tzinfo=timezone.utc).timestamp())),
      ("field_pass", "subscription", True, "month", END))
try:
    sb.checkout_url(db, U(1), "year")
    check("already subscribed -> 409, not a second subscription", False, True)
except sb.BillingError as e:
    check("already subscribed -> 409, not a second subscription", e.status, 409)

# --- portal ---------------------------------------------------------------------------------------
check("portal opens for the stored customer", sb.portal_url(db, U(1)), "https://billing.stripe.com/p/cus_A")
try:
    sb.portal_url(db, U(2))
    check("no billing -> 404 for portal", False, True)
except sb.BillingError as e:
    check("no billing -> 404 for portal", e.status, 404)


# --- webhooks -------------------------------------------------------------------------------------
def signed(event, secret="whsec_test_secret"):
    body = json.dumps(event).encode()
    t = int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return body, f"t={t},v1={sig}"


def evt(kind, obj):
    return {"id": f"evt_{kind}", "object": "event", "type": kind, "data": {"object": obj}}


body, sig = signed(evt("customer.subscription.updated", {"id": "sub_A"}))
try:
    sb.handle_webhook(db, body, sig.replace("v1=", "v1=00"))
    check("forged signature rejected", False, True)
except sb.BillingError as e:
    check("forged signature rejected", e.status, 400)

# Cancel at period end: still Field Pass until the end, but "Ends", not "Renews".
fake.subs["sub_A"] = sub_obj(cancel=True)
check("signed subscription.updated handled", sb.handle_webhook(db, body, sig)["handled"], True)
e = entitlements.get_entitlements(db, U(1))
check("cancel at period end: keeps access, renews False", (e["plan"], e["renews"]), ("field_pass", False))

# Event body says active, Stripe now says canceled: we trust Stripe's CURRENT state.
fake.subs["sub_A"] = sub_obj(status="canceled")
body, sig = signed(evt("customer.subscription.deleted", {"id": "sub_A", "status": "active"}))
sb.handle_webhook(db, body, sig)
check("deleted -> back to free (state fetched fresh, not from the event body)",
      entitlements.get_entitlements(db, U(1))["plan"], "free")

# Replays are harmless: one row per subscription.
sb.handle_webhook(db, body, sig)
check("replayed event: still one row", db.query(Subscription).filter_by(subscription_id="sub_A").count(), 1)

# Invoice events, new API shape (parent.subscription_details), old period field.
fake.subs["sub_B"] = sub_obj(sid="sub_B", uid="2", price=sb.TEST_PRICES["year"], new_api=False)
body, sig = signed(evt("invoice.paid", {"id": "in_1", "parent": {"subscription_details": {"subscription": "sub_B"}}}))
sb.handle_webhook(db, body, sig)
e = entitlements.get_entitlements(db, U(2))
check("invoice.paid (new shape) -> yearly Field Pass for user 2", (e["plan"], db.query(Subscription).filter_by(subscription_id="sub_B").one().interval),
      ("field_pass", "year"))
check("status changes are audit-logged", db.query(AuditLog).filter(AuditLog.action.like("subscription:%")).count() >= 2, True)

fake.subs["sub_X"] = sub_obj(sid="sub_X", price="price_someone_else", uid="1")
fake.subs["sub_X"]["metadata"] = {"user_id": "1"}
body, sig = signed(evt("customer.subscription.created", {"id": "sub_X"}))
sb.handle_webhook(db, body, sig)
check("a non-Field-Pass price is ignored", db.query(Subscription).filter_by(subscription_id="sub_X").count(), 0)
body, sig = signed(evt("payment_intent.created", {"id": "pi_1"}))
check("unrelated events: 200, not handled", sb.handle_webhook(db, body, sig), {"received": True, "handled": False})

# --- HTTP layer -----------------------------------------------------------------------------------
client = TestClient(main.app)
body, sig = signed(evt("customer.subscription.updated", {"id": "sub_B"}))
check("POST /billing/webhook: signed -> 200", client.post("/billing/webhook", content=body, headers={"stripe-signature": sig}).status_code, 200)
check("POST /billing/webhook: unsigned -> 400", client.post("/billing/webhook", content=body).status_code, 400)
check("POST /billing/checkout needs sign-in", client.post("/billing/checkout", json={"interval": "month"}).status_code in (401, 403), True)

# --- account deletion cancels billing first -------------------------------------------------------
from core import account  # noqa: E402
account.delete(db, U(2))
check("deleting an account cancels its live Stripe subscription", fake.cancelled, ["sub_B"])


def broken():
    raise RuntimeError("stripe down")


db.add(User(id=3, email="c@x", firebase_uid="uid-3"))
db.add(Subscription(user_id=3, provider="stripe", subscription_id="sub_C", status="active", customer_id="cus_C"))
db.commit()
fake.v1.subscriptions.cancel = lambda sid: broken()
try:
    account.delete(db, U(3))
    check("Stripe down -> account NOT deleted", False, True)
except RuntimeError:
    db.rollback()
    check("Stripe down -> account NOT deleted", U(3) is not None, True)

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
