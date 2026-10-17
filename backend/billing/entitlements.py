"""
What a user is entitled to - the ONE place that decides (launch step 10).

    get_entitlements(db, user) -> {"plan", "source", "expires_at", "comped", "is_admin", ...}
    require_field_pass(user, db)  FastAPI dependency for gated endpoints (403 otherwise)

Every paywalled endpoint asks here, and the API never returns gated data to
a free user; the frontend only reads the result to draw locks. Nothing the
browser says (an "isPremium" flag) is trusted.

Effective plan = an active paid subscription OR an active grant. A paid
subscription wins when both exist, so revenue numbers stay honest, and
`comped` is True only when a grant alone is what gives access.

Admins come from ADMIN_UIDS (comma-separated Firebase UIDs, set on Render):
the allowlist lives outside the database, so no database edit can make
someone an admin.
"""
import os
from datetime import datetime, timezone

from fastapi import Depends, HTTPException

from billing.models import ACTIVE_STATUSES, EntitlementGrant, Subscription

FREE, FIELD_PASS = "free", "field_pass"
PLAN_NAMES = {FREE: "Free", FIELD_PASS: "Field Pass"}


def _now():
    return datetime.now(timezone.utc)


def _aware(dt):
    """SQLite hands back naive datetimes; Postgres aware ones. Compare as UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def admin_uids() -> set:
    return {u.strip() for u in (os.getenv("ADMIN_UIDS") or "").split(",") if u.strip()}


def is_admin(user) -> bool:
    return bool(user is not None and user.firebase_uid and user.firebase_uid in admin_uids())


def active_subscription(db, user, now=None):
    now = now or _now()
    for s in (db.query(Subscription).filter(Subscription.user_id == user.id,
                                            Subscription.status.in_(ACTIVE_STATUSES))
              .order_by(Subscription.current_period_end.desc())):
        end = _aware(s.current_period_end)
        if end is None or end > now:
            return s
    return None


def active_grant(db, user, now=None):
    """The active grant that lasts longest (no end date beats any date)."""
    now = now or _now()
    best = None
    for g in db.query(EntitlementGrant).filter(EntitlementGrant.user_id == user.id,
                                               EntitlementGrant.revoked_at.is_(None)):
        if _aware(g.starts_at) and _aware(g.starts_at) > now:
            continue
        end = _aware(g.expires_at)
        if end is not None and end <= now:
            continue
        if best is None or end is None or (_aware(best.expires_at) is not None and end > _aware(best.expires_at)):
            best = g
    return best


def get_entitlements(db, user) -> dict:
    out = {"plan": FREE, "plan_name": PLAN_NAMES[FREE], "source": None, "expires_at": None,
           "renews": False, "comped": False, "is_admin": is_admin(user)}
    if user is None:
        return out
    sub = active_subscription(db, user)
    if sub is not None:
        end = _aware(sub.current_period_end)
        return {**out, "plan": FIELD_PASS, "plan_name": PLAN_NAMES[FIELD_PASS], "source": "subscription",
                "expires_at": end.isoformat() if end else None, "renews": not sub.cancel_at_period_end,
                "status": sub.status}
    grant = active_grant(db, user)
    if grant is not None:
        end = _aware(grant.expires_at)
        return {**out, "plan": FIELD_PASS, "plan_name": PLAN_NAMES[FIELD_PASS], "source": grant.source,
                "expires_at": end.isoformat() if end else None, "comped": True}
    return out


def has_field_pass(db, user) -> bool:
    return get_entitlements(db, user)["plan"] == FIELD_PASS


def require_field_pass_dependency(get_db, get_current_user):
    """Build the dependency with main's own get_db / get_current_user."""
    def _dep(db=Depends(get_db), user=Depends(get_current_user)):
        if not has_field_pass(db, user):
            raise HTTPException(status_code=403, detail="This needs Field Pass.")
        return user
    return _dep


def require_admin_dependency(get_current_user):
    def _dep(user=Depends(get_current_user)):
        if not is_admin(user):
            raise HTTPException(status_code=403, detail="Admins only.")
        return user
    return _dep
