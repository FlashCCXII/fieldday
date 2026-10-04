"""
READ-ONLY: who owns which bets. Changes nothing.

    python database/diagnose_bet_owners.py

Prints one line per user: id, masked email, whether the account is bound to
a Firebase sign-in, username, and their bets (total, deleted, first/last
tracked). Used to check a report that one person's bets showed up for
others (Oct 2026).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func  # noqa: E402

from database.db_updater import SessionLocal  # noqa: E402
from core.models import Bet, User  # noqa: E402


def mask(email):
    if not email or "@" not in email:
        return "?"
    name, domain = email.split("@", 1)
    return f"{name[:2]}***@{domain}"


def main():
    db = SessionLocal()
    try:
        rows = (db.query(User, func.count(Bet.id), func.count(Bet.deleted_at),
                         func.min(Bet.created_at), func.max(Bet.created_at))
                .outerjoin(Bet, Bet.user_id == User.id).group_by(User.id).order_by(User.id).all())
        print(f"{'id':>4}  {'email':<24} {'signin':<7} {'username':<16} {'bets':>5} {'del':>4}  first -> last")
        for u, n, deleted, first, last in rows:
            print(f"{u.id:>4}  {mask(u.email):<24} {'yes' if u.firebase_uid else 'NO':<7} "
                  f"{(u.username or '-'):<16} {n:>5} {deleted:>4}  {first} -> {last}")
        orphans = db.query(func.count(Bet.id)).filter(~Bet.user_id.in_(db.query(User.id))).scalar()
        print(f"\nbets whose user no longer exists: {orphans}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
