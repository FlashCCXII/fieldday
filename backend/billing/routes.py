"""
Field Pass endpoints (launch step 10). Registered from main.py with main's
own dependencies.

    GET  /me/entitlements                  your plan (anyone signed in)
    GET  /admin/grants?email=              list grants (admins)
    POST /admin/grants                     give Field Pass (admins)
    POST /admin/grants/{id}/revoke         take it away (admins)
    GET  /admin/audit                      recent admin actions (admins)
    POST /billing/checkout | /billing/sync | /billing/portal | /billing/webhook
                                           Stripe (billing/stripe_billing.py)
"""
from datetime import datetime
from typing import Optional

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from billing import entitlements, grants, stripe_billing
from billing.models import AuditLog


class _GrantIn(BaseModel):
    email: Optional[str] = Field(None, max_length=254)
    username: Optional[str] = Field(None, max_length=40)
    source: str = Field("comp", max_length=20)
    months: Optional[int] = None          # range checked in grants.grant (clear 400)
    reason: Optional[str] = Field(None, max_length=500)


class _RevokeIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=500)


class _CheckoutIn(BaseModel):
    interval: str = Field("month", pattern="^(month|year)$")


class _SyncIn(BaseModel):
    session_id: str = Field(..., min_length=8, max_length=255)


def _billing(fn):
    """Run a Stripe action; its own errors become clean HTTP errors."""
    try:
        return fn()
    except stripe_billing.BillingError as exc:
        raise HTTPException(exc.status, exc.message)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - Stripe/network: never leak details
        print(f"⚠️  billing: {type(exc).__name__}: {exc}")
        raise HTTPException(502, "Couldn't reach the payment provider. Try again in a minute.")


def register(app, get_db, get_current_user):
    admin = entitlements.require_admin_dependency(get_current_user)

    @app.get("/me/entitlements")
    def my_entitlements(db=Depends(get_db), user=Depends(get_current_user)):
        out = entitlements.get_entitlements(db, user)
        sub = entitlements.active_subscription(db, user)
        return {**out, "billing_enabled": stripe_billing.configured(),
                "billing_test_mode": stripe_billing.is_test_mode(),
                "interval": sub.interval if sub is not None else None}

    @app.post("/billing/checkout")
    def billing_checkout(body: _CheckoutIn, db=Depends(get_db), user=Depends(get_current_user)):
        return {"url": _billing(lambda: stripe_billing.checkout_url(db, user, body.interval))}

    @app.post("/billing/sync")
    def billing_sync(body: _SyncIn, db=Depends(get_db), user=Depends(get_current_user)):
        _billing(lambda: stripe_billing.sync_checkout(db, user, body.session_id))
        return entitlements.get_entitlements(db, user)

    @app.post("/billing/portal")
    def billing_portal(db=Depends(get_db), user=Depends(get_current_user)):
        return {"url": _billing(lambda: stripe_billing.portal_url(db, user))}

    @app.post("/billing/webhook")
    async def billing_webhook(request: Request, db=Depends(get_db)):
        payload = await request.body()
        sig = request.headers.get("stripe-signature", "")
        try:
            return stripe_billing.handle_webhook(db, payload, sig)
        except stripe_billing.BillingError as exc:
            raise HTTPException(exc.status, exc.message)

    @app.get("/admin/grants")
    def admin_list_grants(email: Optional[str] = None, db=Depends(get_db), actor=Depends(admin)):
        user = grants.find_user(db, email=email) if email else None
        if email and user is None:
            raise HTTPException(404, "No account with that email.")
        return grants.list_grants(db, user)

    @app.post("/admin/grants")
    def admin_grant(body: _GrantIn, db=Depends(get_db), actor=Depends(admin)):
        target = grants.find_user(db, email=body.email, username=body.username)
        if target is None:
            raise HTTPException(404, "No account with that email or username. They need to sign in once first.")
        try:
            g = grants.grant(db, target, body.source, actor=actor, months=body.months, reason=body.reason)
        except grants.GrantError as exc:
            raise HTTPException(400, str(exc))
        return grants.grant_out(g, target)

    @app.post("/admin/grants/{grant_id}/revoke")
    def admin_revoke(grant_id: int, body: _RevokeIn, db=Depends(get_db), actor=Depends(admin)):
        try:
            g = grants.revoke(db, grant_id, actor=actor, reason=body.reason)
        except grants.GrantError as exc:
            raise HTTPException(400, str(exc))
        return grants.grant_out(g)

    @app.get("/admin/audit")
    def admin_audit(db=Depends(get_db), actor=Depends(admin)):
        rows = db.query(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(200).all()
        iso = lambda d: d.isoformat() if isinstance(d, datetime) else d  # noqa: E731
        return [{"id": a.id, "actor_user_id": a.actor_user_id, "action": a.action, "target_user_id": a.target_user_id,
                 "target_email": a.target_email, "details": a.details, "created_at": iso(a.created_at)} for a in rows]
