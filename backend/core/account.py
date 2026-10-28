"""
Your data, yours to take or delete (launch step 6; promised in the Privacy
Policy, and never behind the paywall).

    export(db, user)  -> everything stored about the account, as plain JSON
    delete(db, user)  -> removes it: bets, follows both ways, the user row

The Firebase sign-in record is removed by the browser right after
(frontend AccountDataCard), since only the signed-in user can delete it
without an Admin SDK service account.
"""
import enum
from datetime import date, datetime

from sqlalchemy import inspect

from billing.models import EntitlementGrant, Subscription
from core.models import Bet, Follow, User

# Stored on the row but not the user's data to download: the image bytes are
# offered separately (avatar_url), and the password hash is a credential.
SKIP_USER = {"avatar", "hashed_password"}


def _plain(v):
    if isinstance(v, enum.Enum):
        return v.value
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, (bytes, bytearray)):
        return None
    return v


def _row(obj, skip=()) -> dict:
    return {c.key: _plain(getattr(obj, c.key)) for c in inspect(obj).mapper.column_attrs if c.key not in skip}


def export(db, user) -> dict:
    by_id = lambda ids: {u.id: u.username for u in db.query(User).filter(User.id.in_(ids))} if ids else {}  # noqa: E731
    following = [f.followee_id for f in db.query(Follow).filter(Follow.follower_id == user.id)]
    followers = [f.follower_id for f in db.query(Follow).filter(Follow.followee_id == user.id)]
    names = by_id(set(following) | set(followers))
    bets = db.query(Bet).filter(Bet.user_id == user.id).order_by(Bet.created_at).all()
    return {
        "exported_at": datetime.utcnow().isoformat() + "Z",
        "account": {**_row(user, SKIP_USER), "has_avatar": bool(user.avatar)},
        "following": [names.get(i) for i in following],
        "followers": [names.get(i) for i in followers],
        "bets": [_row(b) for b in bets],
        "subscriptions": [_row(s) for s in db.query(Subscription).filter(Subscription.user_id == user.id)],
        "field_pass_grants": [_row(g, {"granted_by", "revoked_by"})
                              for g in db.query(EntitlementGrant).filter(EntitlementGrant.user_id == user.id)],
    }


def delete(db, user) -> dict:
    # Stop Stripe billing FIRST: if that fails, the account stays and the
    # caller gets an error, rather than a deleted user still being charged.
    from billing import stripe_billing
    stripe_billing.cancel_all(db, user)
    n_bets = db.query(Bet).filter(Bet.user_id == user.id).delete(synchronize_session=False)
    n_follows = (db.query(Follow)
                 .filter((Follow.follower_id == user.id) | (Follow.followee_id == user.id))
                 .delete(synchronize_session=False))
    # Field Pass records go too. The audit log keeps its rows (an admin
    # record, holding only the email snapshot), as the Privacy Policy allows.
    db.query(EntitlementGrant).filter(EntitlementGrant.user_id == user.id).delete(synchronize_session=False)
    db.query(Subscription).filter(Subscription.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()
    return {"deleted": True, "bets": n_bets, "follows": n_follows}
