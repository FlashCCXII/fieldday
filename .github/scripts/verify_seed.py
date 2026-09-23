#!/usr/bin/env python3
"""
Did the seed actually write anything?

Run from the workflow after seeding, against the same DATABASE_URL. Reads the
tables directly rather than trusting the seeder's own exit code, because the
failure this project keeps hitting is a seed that reports success while the
database is empty:

  * DATABASE_URL unset, so the seeder wrote to a local database three runs in a
    row while the app read Render's. Both "succeeded".
  * The web service OOM-killed mid-seed on 15 September, after TRUNCATE had
    already run. The restarted process reported a clean idle status.

Exits non-zero if a seeded sport has no games, no players or no stats, or if
the NFL has no upcoming fixtures during the season - which is the state that
leaves the matchups screen empty.

Usage:  python verify_seed.py "football basketball"
"""

import os
import sys
from datetime import date, timedelta

TABLES = {
    "football": {
        "teams": "nfl_teams",
        "players": "nfl_players",
        "games": "nfl_games",
        "player stats": "nfl_player_game_stats",
        "team stats": "nfl_team_game_stats",
    },
    "basketball": {
        "teams": "basketball_teams",
        "players": "basketball_players",
        "games": "basketball_games",
        "player stats": "basketball_player_game_stats",
        "team stats": "basketball_team_game_stats",
    },
}

UPCOMING = {
    "football": ("nfl_games", "home_score"),
    "basketball": ("basketball_games", "home_team_score"),
}


def main() -> int:
    sports = (sys.argv[1] if len(sys.argv) > 1 else "both").split()
    if sports == ["both"]:
        sports = ["football", "basketball"]
    # The workflow now passes LEAGUE ids from the registry (plan_refresh.py).
    # Map the ones with checks below; a league without checks yet is skipped
    # with a notice rather than silently verified as some other league.
    league_checks = {"nfl": "football", "nba": "basketball"}
    mapped = []
    for s_ in sports:
        if s_ in TABLES:
            mapped.append(s_)
        elif s_ in league_checks:
            mapped.append(league_checks[s_])
        else:
            print(f"::notice::No seed checks for '{s_}' yet - skipped.")
    sports = list(dict.fromkeys(mapped))

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        print("::error::DATABASE_URL is not set")
        return 1

    from sqlalchemy import create_engine, text  # after the pip install step

    engine = create_engine(url)
    today = date.today()
    failed = False

    with engine.connect() as conn:
        for sport in sports:
            print(f"\n{sport}")
            for label, table in TABLES[sport].items():
                try:
                    n = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
                except Exception as e:
                    print(f"  {label:<13} ERROR {type(e).__name__}")
                    failed = True
                    continue
                print(f"  {label:<13} {n:>8,}")
                if not n:
                    print(f"::error::{table} is empty after seeding {sport}")
                    failed = True

            table, score_col = UPCOMING[sport]
            try:
                upcoming = conn.execute(text(
                    f"SELECT COUNT(*) FROM {table} "
                    f"WHERE {score_col} IS NULL AND game_date >= :today"
                ), {"today": today}).scalar()
                soon = conn.execute(text(
                    f"SELECT COUNT(*) FROM {table} "
                    f"WHERE game_date >= :today AND game_date <= :horizon"
                ), {"today": today, "horizon": today + timedelta(days=8)}).scalar()
            except Exception as e:
                print(f"  fixtures      ERROR {type(e).__name__}")
                failed = True
                continue

            print(f"  upcoming      {upcoming:>8,}  ({soon} inside the next 8 days)")

            if not upcoming:
                # The NBA legitimately has none in the summer. The NFL having
                # none in September means the season's schedule didn't load,
                # and the matchups screen will be empty.
                level = "error" if sport == "football" else "warning"
                print(f"::{level}::{sport} has no upcoming fixtures - the matchups "
                      "screen will fall back to the last completed slate")
                if level == "error":
                    failed = True

            # --- Game environment columns -----------------------------------
            #
            # Checked because they are the project's signature failure shape:
            # a column that exists but is entirely NULL. `yards_allowed` sat
            # empty on every row ever loaded, and the defence sweep returned
            # byte-identical results for every parameter with nothing saying
            # why. These feed the environment adjustment the same way.
            #
            # A WARNING rather than an error. The schedule only carries a
            # posted line once a book has priced the game, so a Tuesday run
            # legitimately finds some of next week's fixtures unpriced - and
            # the adjustment is identity on those rather than wrong.
            if sport == "football":
                for column in ("total_line", "spread_line", "wind"):
                    try:
                        populated = conn.execute(text(
                            f"SELECT COUNT({column}) FROM nfl_games "
                            "WHERE game_date >= :today"
                        ), {"today": today}).scalar()
                    except Exception as e:
                        print(f"  {column:<13} ERROR {type(e).__name__} - column "
                              "missing; run the app once to apply migrations")
                        continue
                    print(f"  {column:<13} {populated:>8,}  of {upcoming} upcoming")
                    if upcoming and not populated:
                        print(f"::warning::{column} is NULL on every upcoming "
                              "fixture - the environment adjustment is inert. "
                              "Expected before books post lines; a problem if "
                              "it persists into game week.")

                # --- Injury report ---------------------------------------
                #
                # Same signature failure as the environment columns: a table
                # that exists and is empty, with the feature silently inert
                # and nothing saying so. This one is worse, because the
                # availability filter FAILS OPEN - no injury rows means every
                # player reads as available, and Top Picks will happily
                # recommend a bet on someone who has been ruled out.
                try:
                    total = conn.execute(text(
                        "SELECT COUNT(*) FROM nfl_injuries")).scalar()
                    designated = conn.execute(text(
                        "SELECT COUNT(*) FROM nfl_injuries "
                        "WHERE report_status IS NOT NULL")).scalar()
                    current = conn.execute(text(
                        "SELECT COUNT(*) FROM nfl_injuries i "
                        "WHERE i.season = (SELECT MAX(season) FROM nfl_games "
                        "                  WHERE game_date <= :today)"
                    ), {"today": today}).scalar()
                except Exception as e:
                    print(f"  injuries      ERROR {type(e).__name__} - table "
                          "missing; run the app once to apply migrations")
                    print("::warning::no injury table - the availability "
                          "filter is inert and ruled-out players will be "
                          "projected and recommended")
                    total = designated = current = 0

                if total:
                    print(f"  injuries      {total:>8,}  "
                          f"({designated:,} with a designation, "
                          f"{current:,} this season)")
                if not total:
                    print("::warning::nfl_injuries is empty - the availability "
                          "filter fails OPEN, so ruled-out players will be "
                          "projected normally and can reach Top Picks")
                elif not current:
                    print("::warning::no injury rows for the current season - "
                          "availability data is stale")

    print("\n" + ("FAILED - see the errors above" if failed else "All checks passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
