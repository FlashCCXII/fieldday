"""
Why did `wind only 1.00` come out byte-identical to the baseline?

Three candidates, and this script tells them apart:
  1. `wind` is NULL for most games (the source stopped populating it);
  2. it's populated but almost no outdoor game clears the 15 mph threshold;
  3. the column is fine and the wind games just aren't in the backtest sample.

Usage:  python analysis/wind_coverage.py [--threshold 15]
Read-only.
"""
import argparse
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402
from database.db_updater import engine  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=15.0)
    args = ap.parse_args()

    sql = text("""
        SELECT season,
               COUNT(*)                                                   AS games,
               COUNT(*) FILTER (WHERE COALESCE(LOWER(roof), '') NOT IN ('dome', 'closed'))
                                                                          AS outdoor,
               COUNT(*) FILTER (WHERE COALESCE(LOWER(roof), '') NOT IN ('dome', 'closed')
                                  AND wind IS NOT NULL)                   AS outdoor_with_wind,
               COUNT(*) FILTER (WHERE COALESCE(LOWER(roof), '') NOT IN ('dome', 'closed')
                                  AND wind > :t)                          AS windy,
               COUNT(*) FILTER (WHERE total_line IS NOT NULL)             AS with_total
        FROM nfl_games
        WHERE home_score IS NOT NULL
        GROUP BY season
        ORDER BY season
    """)
    with engine.connect() as conn:
        rows = conn.execute(sql, {"t": args.threshold}).fetchall()

    print(f"{'season':>6} {'games':>6} {'outdoor':>8} {'w/ wind':>8} {'>' + str(int(args.threshold)) + 'mph':>7} {'w/ total':>9}")
    for r in rows:
        print(f"{r.season:>6} {r.games:>6} {r.outdoor:>8} {r.outdoor_with_wind:>8} {r.windy:>7} {r.with_total:>9}")

    print("\nReading it:")
    print("  'w/ wind' near 0 in recent seasons -> the feed stopped populating wind (candidate 1).")
    print("  'w/ wind' healthy but the windy column tiny -> too few games to move the sweep (candidate 2).")
    print("  both healthy -> the backtest isn't sampling those games; worth a closer look (candidate 3).")


if __name__ == "__main__":
    main()
