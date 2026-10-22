"""
Compute the home and discovery sections ahead of time (hub/cache.py), so
visitors read stored results instead of waiting on aggregates.

    python -m hub.warm                       # everything
    python -m hub.warm --sections trends     # after the odds fetch (lines just changed)
"""
import argparse

SECTIONS = ("upcoming", "picks", "trends", "popular", "users", "play_of_day")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sections", default=",".join(SECTIONS))
    args = ap.parse_args(argv)
    from database.db_updater import SessionLocal, engine
    from database.schema_migrations import run_migrations
    from hub import cache, discovery, home
    run_migrations(engine)
    db = SessionLocal()
    want = [s.strip() for s in args.sections.split(",") if s.strip()]
    jobs = {
        "upcoming": [("all", lambda: home.upcoming(db))],
        "picks": [("all", lambda: home.top_picks(db))],
        "trends": [(lg, (lambda lg=lg: discovery.trends(db, lg))) for lg in discovery.TREND_LEAGUES],
        "popular": [(w, (lambda w=w: discovery.popular(db, w))) for w in ("day", "week")],
        "users": [(w, (lambda w=w: discovery.users_board(db, w))) for w in ("week", "month")],
    }
    if "play_of_day" in want:
        # Written once a day from 10am ET, then frozen; results filled after
        # the game. Runs after each odds refresh, so it sees fresh lines.
        from hub import play_of_day
        try:
            play_of_day.settle_pending(db)
            row = play_of_day.ensure_today(db)
            print(f"  play_of_day: {row.player_name + ' ' + row.market if row else 'none yet'}")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            print(f"::warning::play_of_day failed: {type(exc).__name__}: {exc}")
        want = [w for w in want if w != "play_of_day"]
    try:
        for section in want:
            for key, fn in jobs.get(section, []):
                try:
                    value = fn()
                    cache.store(db, f"{section}:{key}", value)
                    n = len(value.get("items") or value.get("games") or value.get("users") or value.get("picks") or [])
                    print(f"  {section}:{key}  {n} rows")
                except Exception as exc:  # noqa: BLE001 - one section never stops the rest
                    db.rollback()
                    print(f"::warning::{section}:{key} failed: {type(exc).__name__}: {exc}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
