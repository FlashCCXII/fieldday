"""
Give or take away Field Pass without payment, with an audit trail (step 10).

Used by the admin endpoints (billing/routes.py) and the CLI:

    python -m billing.grants grant  --email tester@x.com --source tester --months 12 --reason "founding tester"
    python -m billing.grants grant  --all-users --source tester --months 12 --reason "founding member"
    python -m billing.grants revoke --grant-id 7 --reason "left the test group"
    python -m billing.grants list   [--email someone@x.com]

The CLI runs where DATABASE_URL points (a GitHub Actions job or your own
machine) and records the actor as NULL ("CLI").
"""
import argparse
from datetime import datetime, timedelta, timezone
from typing import Optional

from billing.models import GRANT_SOURCES, AuditLog, EntitlementGrant


class GrantError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc)


def find_user(db, email: Optional[str] = None, username: Optional[str] = None):
    from core.models import User
    q = db.query(User)
    if email:
        return q.filter(User.email.ilike(email.strip())).first()
    if username:
        return q.filter(User.username == username.strip().lower()).first()
    return None


def audit(db, actor, action, target=None, **details):
    db.add(AuditLog(actor_user_id=getattr(actor, "id", None), action=action,
                    target_user_id=getattr(target, "id", None), target_email=getattr(target, "email", None),
                    details=details or None))


def grant(db, target, source: str, actor=None, months: Optional[int] = None, reason: Optional[str] = None,
          expires_at: Optional[datetime] = None) -> EntitlementGrant:
    if target is None:
        raise GrantError("No such user.")
    if source not in GRANT_SOURCES:
        raise GrantError(f"Source must be one of {', '.join(GRANT_SOURCES)}.")
    now = _now()
    if expires_at is None and months:
        if months < 1 or months > 120:
            raise GrantError("Months must be 1-120 (or leave it empty for no end date).")
        expires_at = now + timedelta(days=round(months * 30.44))
    g = EntitlementGrant(user_id=target.id, source=source, reason=(reason or "").strip() or None,
                         granted_by=getattr(actor, "id", None), starts_at=now, expires_at=expires_at)
    db.add(g)
    db.flush()
    audit(db, actor, "grant", target, grant_id=g.id, source=source, reason=g.reason,
          expires_at=expires_at.isoformat() if expires_at else None)
    db.commit()
    return g


def revoke(db, grant_id: int, actor=None, reason: Optional[str] = None) -> EntitlementGrant:
    from core.models import User
    g = db.query(EntitlementGrant).get(grant_id)
    if g is None:
        raise GrantError("No such grant.")
    if g.revoked_at is not None:
        raise GrantError("That grant is already revoked.")
    g.revoked_at, g.revoked_by = _now(), getattr(actor, "id", None)
    audit(db, actor, "revoke", db.query(User).get(g.user_id), grant_id=g.id, reason=(reason or "").strip() or None)
    db.commit()
    return g


def grant_out(g, user=None) -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"id": g.id, "user_id": g.user_id, "email": getattr(user, "email", None),
            "username": getattr(user, "username", None), "plan": g.plan, "source": g.source,
            "reason": g.reason, "granted_by": g.granted_by, "starts_at": iso(g.starts_at),
            "expires_at": iso(g.expires_at), "revoked_at": iso(g.revoked_at)}


def list_grants(db, user=None, include_revoked=True) -> list:
    from core.models import User
    q = db.query(EntitlementGrant, User).join(User, User.id == EntitlementGrant.user_id)
    if user is not None:
        q = q.filter(EntitlementGrant.user_id == user.id)
    if not include_revoked:
        q = q.filter(EntitlementGrant.revoked_at.is_(None))
    return [grant_out(g, u) for g, u in q.order_by(EntitlementGrant.created_at.desc(), EntitlementGrant.id.desc()).limit(500)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grant")
    who = g.add_mutually_exclusive_group(required=True)
    who.add_argument("--email")
    who.add_argument("--username")
    who.add_argument("--all-users", action="store_true", help="every existing account (founding members)")
    g.add_argument("--source", required=True, choices=GRANT_SOURCES)
    g.add_argument("--months", type=int, help="leave out for no end date")
    g.add_argument("--reason")
    r = sub.add_parser("revoke")
    r.add_argument("--grant-id", type=int, required=True)
    r.add_argument("--reason")
    ls = sub.add_parser("list")
    ls.add_argument("--email")
    args = ap.parse_args(argv)

    from database.db_updater import SessionLocal, engine
    from database.schema_migrations import run_migrations
    run_migrations(engine)
    db = SessionLocal()
    try:
        if args.cmd == "grant":
            if args.all_users:
                from core.models import User
                from billing.entitlements import has_field_pass
                n = 0
                for u in db.query(User).order_by(User.id):
                    if has_field_pass(db, u):
                        continue                      # already has it; don't stack grants
                    grant(db, u, args.source, months=args.months, reason=args.reason)
                    n += 1
                print(f"Granted Field Pass to {n} account(s).")
            else:
                u = find_user(db, email=args.email, username=args.username)
                out = grant(db, u, args.source, months=args.months, reason=args.reason)
                print(f"Granted: {grant_out(out, u)}")
        elif args.cmd == "revoke":
            print(f"Revoked: {grant_out(revoke(db, args.grant_id, reason=args.reason))}")
        else:
            u = find_user(db, email=args.email) if args.email else None
            for row in list_grants(db, u):
                print(row)
    except GrantError as exc:
        raise SystemExit(f"Error: {exc}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
