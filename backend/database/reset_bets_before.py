"""
Fresh start: PERMANENTLY delete every bet (all users) tracked before a date.

    python database/reset_bets_before.py                 # dry run: counts only
    python database/reset_bets_before.py --apply         # asks you to type DELETE

Default cut-off: 3 Oct 2026, midnight US Eastern - everything from before the
sign-in fix had mixed owners (database/fix_misattributed_bets.py explains),
so history restarts from that day for everyone. This is a HARD delete -
unlike the app's own delete it can't be undone - so take a backup first if
you might want them back:
    pg_dump "$DATABASE_URL" -t bets > bets_backup.sql
"""
import argparse
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func  # noqa: E402

from core.clock import ET  # noqa: E402
from core.models import Bet  # noqa: E402


def main(argv=None, session_factory=None, confirm=input):
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", default="2026-10-03", help="delete bets tracked before this date (US Eastern midnight)")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    cutoff = datetime.fromisoformat(args.before).replace(tzinfo=ET)

    if session_factory is None:
        from database.db_updater import SessionLocal as session_factory
    db = session_factory()
    try:
        q = db.query(Bet).filter(Bet.created_at < cutoff)
        n = q.count()
        users = db.query(func.count(func.distinct(Bet.user_id))).filter(Bet.created_at < cutoff).scalar()
        kept = db.query(Bet).filter(Bet.created_at >= cutoff).count()
        print(f"Bets tracked before {cutoff:%Y-%m-%d %H:%M %Z}: {n} (across {users} accounts)")
        print(f"Bets kept (on/after): {kept}")
        if not n:
            return 0
        if not args.apply:
            print("Dry run - nothing deleted. Add --apply to delete them permanently.")
            return 0
        if confirm(f"Permanently delete {n} bets? Type DELETE to confirm: ").strip() != "DELETE":
            print("Not confirmed - nothing deleted.")
            return 1
        q.delete(synchronize_session=False)
        db.commit()
        print(f"Deleted {n} bets.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
