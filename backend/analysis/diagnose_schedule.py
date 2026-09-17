#!/usr/bin/env python3
"""
Why is the matchups screen empty?

/schedule returns [] in exactly one case: there are no games in the table at
all - not even completed ones to fall back on. So an empty screen is almost
always one of three things, and this says which:

  1. The app is reading a DIFFERENT DATABASE from the one that was seeded.
     This has happened on this project before: three consecutive seeding runs
     wrote to a local database while the app read Render's, and nothing
     reported it because both "succeeded".
  2. The seed hasn't run since the season-derivation fix, so the newest game
     is last season's Super Bowl and nothing is upcoming.
  3. The seed ran but loaded fixtures only for seasons nobody is looking at.

Run it against whichever database you want to inspect:

    # local
    python analysis/diagnose_schedule.py

    # production
    DATABASE_URL='postgresql://...' python analysis/diagnose_schedule.py
"""

import os
import sys
from datetime import date, timedelta

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
from sqlalchemy import text

load_dotenv()

from database.db_updater import engine  # noqa: E402

TODAY = date.today()
HORIZON = TODAY + timedelta(days=8)  # the window /schedule uses


def scalar(conn, sql):
    try:
        return conn.execute(text(sql)).scalar()
    except Exception as e:
        return f"ERROR: {type(e).__name__}"


def rows(conn, sql, limit=10):
    try:
        return conn.execute(text(sql)).fetchall()[:limit]
    except Exception as e:
        return [(f"ERROR: {type(e).__name__}: {e}",)]


def main():
    url = os.getenv("DATABASE_URL", "")
    print(f"Database: {url.rsplit('@', 1)[-1] or '(not set)'}")
    print(f"Today:    {TODAY}   window: {TODAY} .. {HORIZON}\n")

    with engine.connect() as conn:
        for league, table, date_col, score_col in (
            ("NFL", "nfl_games", "game_date", "home_score"),
            ("NBA", "basketball_games", "game_date", "home_team_score"),
        ):
            print("=" * 62)
            print(league)
            print("=" * 62)

            total = scalar(conn, f"SELECT COUNT(*) FROM {table}")
            print(f"  games in table:        {total}")
            if total == 0:
                print("  >> EMPTY. The app is pointed at an unseeded database, or the")
                print("     seed wrote somewhere else. Compare the connection string")
                print("     above with what the seeder printed as 'Seeding target'.")
                print()
                continue

            print(f"  earliest / latest:     {scalar(conn, f'SELECT MIN({date_col}) FROM {table}')}"
                  f"  ..  {scalar(conn, f'SELECT MAX({date_col}) FROM {table}')}")
            unplayed = scalar(conn, f"SELECT COUNT(*) FROM {table} WHERE {score_col} IS NULL")
            print(f"  unplayed fixtures:     {unplayed}")

            in_window = scalar(
                conn,
                f"SELECT COUNT(*) FROM {table} "
                f"WHERE {date_col} >= '{TODAY}' AND {date_col} <= '{HORIZON}'",
            )
            print(f"  inside /schedule's 8-day window: {in_window}")

            if in_window:
                print("  >> The endpoint should be returning these. If the screen is")
                print("     still empty the problem is the running app, not the data -")
                print("     check the deploy shipped and curl /schedule directly.")
            elif unplayed:
                nxt = scalar(conn, f"SELECT MIN({date_col}) FROM {table} "
                                   f"WHERE {score_col} IS NULL AND {date_col} >= '{TODAY}'")
                print(f"  >> Nothing this week; next fixture is {nxt}.")
                print("     Expected for the NBA in September. For the NFL it means the")
                print("     current season's schedule wasn't loaded - reseed.")
            else:
                print("  >> No unplayed fixtures at all, so the screen can only show the")
                print("     last completed slate. Reseed: the schedule ingest is what")
                print("     loads future games.")

            if table == "nfl_games":
                print("\n  games per season:")
                for season, n, played in rows(
                    conn,
                    "SELECT season, COUNT(*), COUNT(home_score) FROM nfl_games "
                    "GROUP BY season ORDER BY season",
                ):
                    print(f"    {season}: {n:>4} fixtures, {played:>4} played")
            print()

        # A seed that "worked" while writing nothing is the failure mode with
        # form on this project, so show what the app itself recorded.
        print("=" * 62)
        print("LAST SEED RUNS (as the app recorded them)")
        print("=" * 62)
        seed_rows = rows(
            conn,
            "SELECT sport, status, started_at, finished_at, error "
            "FROM seed_runs ORDER BY started_at DESC LIMIT 6",
        )
        if not seed_rows:
            print("  none recorded - no seed has run through the API on this database.")
            print("  (running the seeder script directly does not write seed_runs)")
        for r in seed_rows:
            print(f"  {r[0]:<11} {r[1]:<8} {r[2]}  {r[4] or ''}")

    print("\nIf the data looks right here but the app disagrees, the app is")
    print("reading a different database. That is the single most likely cause.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
