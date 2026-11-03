"""
python -m availability.refresh [--league nba] [--league nhl]

Fetch ESPN's injury feeds and append any changes (availability/store.py).
The web app runs this on its own schedule (availability/poller.py); this is
for a manual run or a scheduled job.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--league", action="append", help="repeatable; default: every live league with a feed")
    args = ap.parse_args(argv)
    from database.db_updater import SessionLocal, engine
    from database.schema_migrations import create_new_tables
    from availability import store
    create_new_tables(engine)
    db = SessionLocal()
    try:
        out = store.refresh(db, args.league)
    finally:
        db.close()
    return 1 if out and all("error" in v for v in out.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
