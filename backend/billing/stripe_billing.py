"""
Stripe for Field Pass (launch Phase 1): hosted Checkout, the customer portal,
and the webhook that turns Stripe's subscription state into rows in
`subscriptions` (billing/models.py). billing/entitlements.py then decides
access from those rows - nothing here grants anything directly.

    POST /billing/checkout   {interval: "month"|"year"} -> {url}  (Stripe-hosted page)
    POST /billing/sync       {session_id}                -> your plan, right after Checkout
    POST /billing/portal                                 -> {url}  (cancel, change card, switch plan)
    POST /billing/webhook    Stripe -> us, signature-checked

CONFIG (Render env - never in git)
    STRIPE_SECRET_KEY        sk_test_... first, sk_live_... at launch
    STRIPE_WEBHOOK_SECRET    whsec_... from the webhook endpoint in Stripe
    STRIPE_PRICE_MONTHLY     price_... (live prices differ from test ones)
    STRIPE_PRICE_YEARLY      price_...
    STRIPE_AUTOMATIC_TAX     "1" (default) - needs the business address in
                             Stripe > Settings > Tax, or Checkout errors
    PUBLIC_SITE_URL          optional; else https://<CANONICAL_HOST>

WHY SYNC FROM STRIPE, NOT FROM THE EVENT BODY
Webhooks arrive out of order and can repeat. Every event just names a
subscription; we fetch its CURRENT state and upsert one row keyed by the
subscription id. Replays and reordering then can't leave a stale status.
"""
import os
from datetime import datetime, timezone

from billing.models import AuditLog, Subscription

# The test-mode prices created Oct 2026. Used only with a test key and no
# env override, so live mode can never silently charge a test price id.
TEST_PRICES = {"month": "price_1UVf4yQUm9FZEC9bfBofFRxG", "year": "price_1UVf5dQUm9FZEC9bNNvMuk8A"}
PLAN = "field_pass"


class BillingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def secret_key() -> str:
    return (os.getenv("STRIPE_SECRET_KEY") or "").strip()


def configured() -> bool:
    return secret_key().startswith(("sk_test_", "sk_live_", "rk_test_", "rk_live_"))


def is_test_mode() -> bool:
    return secret_key().startswith(("sk_test_", "rk_test_"))


def prices() -> dict:
    out = {"month": (os.getenv("STRIPE_PRICE_MONTHLY") or "").strip(),
           "year": (os.getenv("STRIPE_PRICE_YEARLY") or "").strip()}
    if is_test_mode():
        out = {k: v or TEST_PRICES[k] for k, v in out.items()}
    return out


def site_url() -> str:
    url = (os.getenv("PUBLIC_SITE_URL") or "").strip().rstrip("/")
    if url:
        return url
    host = (os.getenv("CANONICAL_HOST") or "www.fielddayplays.com").strip().rstrip("/")
    return f"https://{host}"


def _client():
    import stripe
    if not configured():
        raise BillingError(503, "Payments aren't switched on yet.")
    return stripe.StripeClient(secret_key())


def _plain(obj):
    """StripeObject -> plain dict (stripe-python 15+ objects aren't dicts)."""
    if obj is None:
        return {}
    return obj.to_dict() if hasattr(obj, "to_dict") else dict(obj)


def _ts(v):
    return datetime.fromtimestamp(int(v), tz=timezone.utc) if v else None


# --- reading a subscription ---------------------------------------------------

def _first_item(sub: dict) -> dict:
    items = (sub.get("items") or {}).get("data") or []
    return items[0] if items else {}


def period_end(sub: dict):
    # Newer API versions moved current_period_end onto the subscription ITEM.
    return _ts(sub.get("current_period_end") or _first_item(sub).get("current_period_end"))


def interval_of(sub: dict):
    price = _first_item(sub).get("price") or {}
    return (price.get("recurring") or {}).get("interval")


def is_field_pass(sub: dict) -> bool:
    price_id = (_first_item(sub).get("price") or {}).get("id")
    known = {p for p in prices().values() if p}
    return price_id in known or (sub.get("metadata") or {}).get("plan") == PLAN


def _id(v):
    """An expandable field is either an id string or an object with one."""
    if isinstance(v, dict):
        return v.get("id")
    return v


# --- writing it ---------------------------------------------------------------

def upsert(db, sub: dict, user_id_hint=None):
    """
    Store Stripe's current view of one subscription. Returns the row, or None
    when it can't be tied to a Field Day account (logged, not raised: a
    webhook must still answer 200 or Stripe retries it for days).
    """
    from core.models import User
    sub_id = sub.get("id")
    row = db.query(Subscription).filter(Subscription.subscription_id == sub_id).first()
    meta_uid = (sub.get("metadata") or {}).get("user_id")
    user_id = row.user_id if row else None
    for cand in (meta_uid, user_id_hint):
        if user_id is None and cand not in (None, ""):
            try:
                user_id = int(cand)
            except (TypeError, ValueError):
                pass
    if user_id is None or db.query(User).filter(User.id == user_id).first() is None:
        print(f"⚠️  stripe: subscription {sub_id} has no Field Day account - skipped")
        return None
    if not is_field_pass(sub):
        print(f"⚠️  stripe: subscription {sub_id} isn't a Field Pass price - skipped")
        return None

    status = sub.get("status") or "unknown"
    before = row.status if row else None
    if row is None:
        row = Subscription(user_id=user_id, provider="stripe", subscription_id=sub_id, plan=PLAN)
        db.add(row)
    row.customer_id = _id(sub.get("customer"))
    row.status = status
    row.interval = interval_of(sub)
    row.current_period_end = period_end(sub)
    row.cancel_at_period_end = bool(sub.get("cancel_at_period_end") or sub.get("cancel_at"))
    if before != status:
        db.add(AuditLog(actor_user_id=None, action=f"subscription:{status}", target_user_id=user_id,
                        details={"provider": "stripe", "subscription_id": sub_id, "from": before,
                                 "interval": row.interval}))
    db.commit()
    return row


def sync_subscription(db, sub_id: str, user_id_hint=None, client=None):
    client = client or _client()
    return upsert(db, _plain(client.v1.subscriptions.retrieve(sub_id)), user_id_hint)


# --- the user-facing actions ----------------------------------------------------

def _customer_id(db, user):
    row = (db.query(Subscription).filter(Subscription.user_id == user.id, Subscription.provider == "stripe",
                                         Subscription.customer_id.isnot(None))
           .order_by(Subscription.id.desc()).first())
    return row.customer_id if row else None


def checkout_url(db, user, interval: str) -> str:
    from billing.entitlements import active_subscription
    price = prices().get(interval)
    if not price:
        raise BillingError(400 if interval not in ("month", "year") else 503, "That plan isn't available.")
    if active_subscription(db, user) is not None:
        raise BillingError(409, "You already have Field Pass. Manage it under Settings > Plan.")
    site = site_url()
    params = {
        "mode": "subscription",
        "line_items": [{"price": price, "quantity": 1}],
        "success_url": f"{site}/settings?billing=success&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{site}/settings?billing=cancel",
        "client_reference_id": str(user.id),
        "metadata": {"user_id": str(user.id)},
        "subscription_data": {"metadata": {"user_id": str(user.id), "plan": PLAN}},
        "allow_promotion_codes": True,
    }
    if (os.getenv("STRIPE_AUTOMATIC_TAX") or "1").strip() not in ("0", "false", "no"):
        params["automatic_tax"] = {"enabled": True}
        params["billing_address_collection"] = "required"
    customer = _customer_id(db, user)
    if customer:
        params["customer"] = customer
        if "automatic_tax" in params:
            params["customer_update"] = {"address": "auto", "name": "auto"}
    elif user.email:
        params["customer_email"] = user.email
    session = _plain(_client().v1.checkout.sessions.create(params))
    return session["url"]


def sync_checkout(db, user, session_id: str):
    """Right after Checkout redirects back: don't wait for the webhook."""
    client = _client()
    s = _plain(client.v1.checkout.sessions.retrieve(session_id))
    if str(s.get("client_reference_id")) != str(user.id):
        raise BillingError(403, "That checkout belongs to another account.")
    sub_id = _id(s.get("subscription"))
    if not sub_id:
        return None
    return sync_subscription(db, sub_id, user.id, client)


def portal_url(db, user) -> str:
    customer = _customer_id(db, user)
    if not customer:
        raise BillingError(404, "No Field Pass billing on this account.")
    session = _plain(_client().v1.billing_portal.sessions.create(
        {"customer": customer, "return_url": f"{site_url()}/settings"}))
    return session["url"]


def cancel_all(db, user):
    """Account deletion: stop every live Stripe subscription NOW (no refund).
    Raises if Stripe can't be reached, so nobody is billed after deleting."""
    live = (db.query(Subscription).filter(Subscription.user_id == user.id, Subscription.provider == "stripe",
                                          Subscription.status.notin_(("canceled", "incomplete_expired")))
            .all())
    if not live:
        return 0
    client = _client()
    for row in live:
        client.v1.subscriptions.cancel(row.subscription_id)
    return len(live)


# --- webhook --------------------------------------------------------------------

SUBSCRIPTION_EVENTS = {
    "customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted",
    "customer.subscription.paused", "customer.subscription.resumed",
}
INVOICE_EVENTS = {"invoice.paid", "invoice.payment_failed"}


def _invoice_subscription(inv: dict):
    # Older API versions: invoice.subscription. Newer: under parent.
    sub = inv.get("subscription")
    if not sub:
        sub = ((inv.get("parent") or {}).get("subscription_details") or {}).get("subscription")
    return _id(sub)


def handle_webhook(db, payload: bytes, signature: str) -> dict:
    secret = (os.getenv("STRIPE_WEBHOOK_SECRET") or "").strip()
    if not secret or not configured():
        raise BillingError(503, "Webhook not configured.")
    import stripe
    try:
        event = _plain(stripe.StripeClient(secret_key()).construct_event(payload, signature, secret))
    except (ValueError, stripe.SignatureVerificationError):
        raise BillingError(400, "Bad signature.")
    kind = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}
    if kind == "checkout.session.completed":
        sub_id = _id(obj.get("subscription"))
        if sub_id:
            sync_subscription(db, sub_id, obj.get("client_reference_id"))
    elif kind in SUBSCRIPTION_EVENTS:
        sync_subscription(db, obj.get("id"))
    elif kind in INVOICE_EVENTS:
        sub_id = _invoice_subscription(obj)
        if sub_id:
            sync_subscription(db, sub_id)
    else:
        return {"received": True, "handled": False}
    return {"received": True, "handled": True}
