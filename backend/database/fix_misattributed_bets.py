"""
Bets saved to the WRONG account before the sign-in fix (commit 474829b,
22 Sept 2026), and how to clear or move them.

WHAT HAPPENED. The old sign-in matched users on
    email == X  OR  firebase_uid == <uid>
but the uid it read was always None, so the second half became
"firebase_uid IS NULL" - the first account that had no uid yet. Every
sign-in in that period therefore landed on that one account, and everyone's
bets were saved to it. After the fix, that account's real owner signed in,
was matched by email, and now sees those bets as his.

Bets don't record who placed them beyond user_id, so the original owners
can't be worked out automatically. This script lets you look, then either
remove them from the account (hidden AND excluded from public stats) or
move specific ones to the person who says they're theirs.

    # 1. look (read-only): accounts holding bets from before the fix
    python database/fix_misattributed_bets.py

    # 2. list one account's pre-fix bets
    python database/fix_misattributed_bets.py --user someone@example.com

    # 3a. clear them from that account (keeping any ids he recognises)
    python database/fix_misattributed_bets.py --user someone@example.com --clear --keep 41 42 --apply

    # 3b. or move specific bets to their real owner
    python database/fix_misattributed_bets.py --move 17 18 19 --to theirname --apply

"Clear" is a soft delete with deleted_at = created_at, which core/social.py
treats as never placed (not counted publicly). Undo by clearing deleted_at.
Nothing changes without --apply.
"""
import argparse
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func  # noqa: E402

from core.models import Bet, User  # noqa: E402

CUTOVER = "2026-09-23"     # day after the fix was committed; override with --before


def find_user(db, ident):
    ident = (ident or "").strip().lower().lstrip("@")
    return (db.query(User).filter((func.lower(User.email) == ident) | (User.username == ident)).first())


def mask(email):
    name, _, domain = (email or "?").partition("@")
    return f"{name[:2]}***@{domain}" if domain else "?"


def describe(b):
    who = b.nfl_player_id or b.basketball_player_id or b.subject_ref or "-"
    return (f"  #{b.id:<6} {str(b.created_at)[:16]}  {b.league or '?':<4} {b.prop_type:<18} "
            f"{getattr(b.direction, 'value', b.direction):<5} {b.line:<7g} subject={who}  "
            f"{getattr(b.status, 'value', b.status)}{'  (deleted)' if b.deleted_at else ''}")


def main(argv=None, session_factory=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", default=CUTOVER, help="bets created before this date (YYYY-MM-DD)")
    ap.add_argument("--user", help="email or username of the account to inspect / clear")
    ap.add_argument("--clear", action="store_true")
    ap.add_argument("--keep", nargs="*", type=int, default=[])
    ap.add_argument("--move", nargs="*", type=int, default=[])
    ap.add_argument("--to", help="email or username to move --move bets to")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    cutover = datetime.fromisoformat(args.before)

    if session_factory is None:
        from database.db_updater import SessionLocal as session_factory
    db = session_factory()
    try:
        if args.move:
            target = find_user(db, args.to)
            if target is None:
                print(f"No account matches {args.to!r}.")
                return 1
            bets = db.query(Bet).filter(Bet.id.in_(args.move)).all()
            for b in bets:
                print(describe(b), f"-> user {target.id}")
                b.user_id = target.id
            return _finish(db, args.apply, f"moved {len(bets)} bets to user {target.id}")

        if not args.user:
            rows = (db.query(User, func.count(Bet.id)).join(Bet, Bet.user_id == User.id)
                    .filter(Bet.created_at < cutover).group_by(User.id).order_by(func.count(Bet.id).desc()).all())
            print(f"Accounts holding bets created before {args.before}:")
            for u, n in rows:
                print(f"  user {u.id:<4} {mask(u.email):<24} {(u.username or '-'):<16} {n} bets")
            print("\nRe-run with --user <email or username> to list one account's bets.")
            return 0

        u = find_user(db, args.user)
        if u is None:
            print(f"No account matches {args.user!r}.")
            return 1
        bets = (db.query(Bet).filter(Bet.user_id == u.id, Bet.created_at < cutover)
                .order_by(Bet.created_at).all())
        print(f"user {u.id} {mask(u.email)}: {len(bets)} bets created before {args.before}")
        for b in bets:
            print(describe(b) + ("   KEEP" if b.id in args.keep else ""))
        if not args.clear:
            return 0
        cleared = 0
        for b in bets:
            if b.id in args.keep or b.deleted_at is not None:
                continue
            b.deleted_at = b.created_at
            cleared += 1
        return _finish(db, args.apply, f"cleared {cleared} bets from user {u.id}")
    finally:
        db.close()


def _finish(db, apply, what):
    if apply:
        db.commit()
        print(f"\nApplied: {what}.")
    else:
        db.rollback()
        print(f"\nDry run - would have {what}. Add --apply to do it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
