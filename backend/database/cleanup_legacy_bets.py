"""
One-off: bets tracked before slips existed (no slip_id).

    python database/cleanup_legacy_bets.py                     # dry run: what would change
    python database/cleanup_legacy_bets.py --mode backfill --apply
    python database/cleanup_legacy_bets.py --mode delete --apply

LEGACY = slip_id IS NULL. Since Oct 2026 every new bet gets one (singles a
one-leg slip), so a NULL marks a pre-slip bet exactly.

--mode backfill (recommended): recover the real slips instead of losing the
history. Not a guess: before slip_id, a slip was still ONE request writing
its legs in ONE transaction, and created_at defaults to Postgres now(),
which is the TRANSACTION start time - identical, to the microsecond, for
every leg of that request and different for every other request. So legs
sharing (user, created_at) exactly are one slip; anything else is a single.

--mode delete: soft-delete them (deleted_at set), hidden from history and
excluded from public stats (deleted at creation time - see
core/social.counts_publicly). Restorable by clearing deleted_at.

Dry run by default; nothing changes without --apply.
"""
import argparse
import os
import sys
import uuid
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from core.models import Bet  # noqa: E402


def plan(db):
    legacy = (db.query(Bet).filter(Bet.slip_id.is_(None), Bet.deleted_at.is_(None))
              .order_by(Bet.created_at).all())
    groups = defaultdict(list)
    for b in legacy:
        groups[(b.user_id, b.created_at)].append(b)
    return legacy, list(groups.values())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("backfill", "delete"), default="backfill")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    run_migrations(engine)
    db = SessionLocal()
    try:
        legacy, groups = plan(db)
        multi = [g for g in groups if len(g) > 1]
        print(f"Legacy bets (no slip_id): {len(legacy)}")
        print(f"  -> {len(multi)} multi-leg slips ({sum(len(g) for g in multi)} legs) "
              f"+ {len(groups) - len(multi)} singles")
        if not legacy:
            return 0
        if args.mode == "backfill":
            for g in groups:
                sid = uuid.uuid4().hex
                for b in g:
                    b.slip_id = sid
        else:
            for b in legacy:
                b.deleted_at = b.created_at
        if args.apply:
            db.commit()
            print(f"Applied: {args.mode}.")
        else:
            db.rollback()
            print(f"Dry run - nothing changed. Re-run with --apply to {args.mode}.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
