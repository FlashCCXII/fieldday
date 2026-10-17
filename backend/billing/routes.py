"""
Field Pass endpoints (launch step 10). Registered from main.py with main's
own dependencies.

    GET  /me/entitlements                  your plan (anyone signed in)
    GET  /admin/grants?email=              list grants (admins)
    POST /admin/grants                     give Field Pass (admins)
    POST /admin/grants/{id}/revoke         take it away (admins)
    GET  /admin/audit                      recent admin actions (admins)
"""
from datetime import datetime
from typing import Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel

from billing import entitlements, grants
from billing.models import AuditLog


class _GrantIn(BaseModel):
    email: Optional[str] = None
    username: Optional[str] = None
    source: str = "comp"
    months: Optional[int] = None
    reason: Optional[str] = None


class _RevokeIn(BaseModel):
    reason: Optional[str] = None


def register(app, get_db, get_current_user):
    admin = entitlements.require_admin_dependency(get_current_user)

    @app.get("/me/entitlements")
    def my_entitlements(db=Depends(get_db), user=Depends(get_current_user)):
        return entitlements.get_entitlements(db, user)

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
