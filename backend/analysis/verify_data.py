#!/usr/bin/env python3
"""
Did the seed actually produce usable data?

The seeder's own output tells you rows were written. It doesn't tell you the
columns inside them are populated, and that is the failure this project keeps
hitting:

  * `interceptions` was NULL for a whole season because two feeds spell it
    differently, and every QB projected ~0 INTs.
  * `yards_allowed` was NULL on every row ever loaded because the column was
    declared but never in the insert list.
  * Players were filed under the team they played for five years ago.

Each was a silent all-NULL column, not an error. This checks the values.

    python analysis/verify_data.py
    DATABASE_URL='postgresql://...' python analysis/verify_data.py
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
from sqlalchemy import text

load_dotenv()

from database.db_updater import engine  # noqa: E402
from database.seasons import current_nfl_season  # noqa: E402

SEASON = current_nfl_season()
problems = []


def q(conn, sql, **params):
    try:
        return conn.execute(text(sql), params).fetchall()
    except Exception as e:
        problems.append(f"query failed: {type(e).__name__}: {e}")
        return []


def one(conn, sql, **params):
    rows = q(conn, sql, **params)
    return rows[0][0] if rows else None


def section(title):
    print(f"\n{'=' * 62}\n{title}\n{'=' * 62}")


def main():
    print(f"Database: {os.getenv('DATABASE_URL', '').rsplit('@', 1)[-1]}")
    print(f"Current NFL season: {SEASON}")

    with engine.connect() as conn:
        # --- Coverage --------------------------------------------------
        section("SEASONS")
        for season, games, played, stats in q(conn, """
            SELECT g.season,
                   COUNT(DISTINCT g.id),
                   COUNT(DISTINCT CASE WHEN g.home_score IS NOT NULL THEN g.id END),
                   COUNT(s.id)
            FROM nfl_games g
            LEFT JOIN nfl_player_game_stats s ON s.game_id = g.id
            GROUP BY g.season ORDER BY g.season
        """):
            print(f"  {season}: {games:>4} games, {played:>4} played, {stats:>7,} stat lines")

        current = one(conn, "SELECT COUNT(*) FROM nfl_games WHERE season = :s", s=SEASON)
        if not current:
            problems.append(f"{SEASON} has no games at all")

        # --- Column health: the all-NULL failure mode -------------------
        # Scoped to the current season, since older seasons legitimately lack
        # some columns (the legacy feed omitted kickers entirely).
        section(f"ARE THE {SEASON} COLUMNS ACTUALLY POPULATED?")
        checks = [
            ("passing_yards", "QB", None),
            ("interceptions", "QB", "was NULL for a whole season once"),
            ("rushing_yards", "RB", None),
            ("receiving_yards", "WR", None),
            ("targets", "WR", "newly added"),
            ("offense_snaps", "WR", "drives the depth ranking"),
            ("field_goals_made", "K", "newly added"),
            ("field_goals_attempted", "K", "newly added"),
            ("extra_points_made", "K", "newly added"),
        ]
        for column, position, note in checks:
            row = q(conn, f"""
                SELECT COUNT(*), COUNT(s.{column}),
                       COUNT(CASE WHEN s.{column} > 0 THEN 1 END)
                FROM nfl_player_game_stats s
                JOIN nfl_games g ON s.game_id = g.id
                JOIN nfl_players p ON p.id = s.player_id
                WHERE g.season = :s AND p.position = :pos
            """, s=SEASON, pos=position)
            if not row:
                continue
            total, non_null, positive = row[0]
            suffix = f"   ({note})" if note else ""
            if not total:
                print(f"  {column:<24} no {position} rows at all{suffix}")
                problems.append(f"no {position} stat rows for {SEASON}")
            elif not non_null:
                print(f"  {column:<24} ALL NULL across {total} {position} rows{suffix}")
                problems.append(f"{column} is entirely NULL for {SEASON}")
            elif not positive:
                # Zero rather than NULL usually means the ORM's column default
                # fired because the source feed had no such column. Same
                # diagnosis, different shape.
                print(f"  {column:<24} present but ALWAYS ZERO across {total} "
                      f"{position} rows{suffix}")
                problems.append(f"{column} is never above zero for {SEASON}")
            else:
                print(f"  {column:<24} {positive}/{total} {position} rows non-zero{suffix}")

        # --- Team defence, which feeds the defensive adjustment ---------
        section("TEAM DEFENCE COLUMNS")
        for column in ("yards_allowed", "passing_yards_allowed", "rushing_yards_allowed"):
            row = q(conn, f"""
                SELECT COUNT(*), COUNT(t.{column})
                FROM nfl_team_game_stats t
                JOIN nfl_games g ON t.game_id = g.id
                WHERE g.season = :s
            """, s=SEASON)
            if not row:
                continue
            total, non_null = row[0]
            if total and not non_null:
                print(f"  {column:<24} ALL NULL  <- the defence adjustment will be inert")
                problems.append(f"{column} is entirely NULL")
            else:
                print(f"  {column:<24} {non_null}/{total} populated")

        # --- Roster currency -------------------------------------------
        section("ROSTER CURRENCY")
        print("  Players filed under a team they have not played for this season:")
        stale = q(conn, """
            SELECT p.display_name, p.position, p.team_abbr, s.team_abbr, COUNT(*)
            FROM nfl_players p
            JOIN nfl_player_game_stats s ON s.player_id = p.id
            JOIN nfl_games g ON g.id = s.game_id
            WHERE g.season = :s AND s.team_abbr <> p.team_abbr
            GROUP BY p.display_name, p.position, p.team_abbr, s.team_abbr
            ORDER BY COUNT(*) DESC LIMIT 8
        """, s=SEASON)
        if stale:
            for name, pos, roster_team, played_for, n in stale:
                print(f"    {name} ({pos}): roster says {roster_team}, "
                      f"played {n}x for {played_for}")
            print("    ^ in-season trades are normal here; a long list is not")
        else:
            print("    none - every player's roster team matches where they played")

        # Spot-check the two a tester reported. Not a pass/fail - just show
        # what the database says so it can be eyeballed against reality.
        print("\n  Spot checks:")
        for name in ("Likely", "Dobbins", "Walker"):
            for display, pos, team in q(conn, """
                SELECT display_name, position, team_abbr FROM nfl_players
                WHERE LOWER(display_name) LIKE LOWER(:pat)
                ORDER BY display_name LIMIT 3
            """, pat=f"%{name}%"):
                print(f"    {display:<24} {pos or '--':<3} {team}")

        # --- Kickers exist at all ---------------------------------------
        section("KICKERS")
        n_k = one(conn, "SELECT COUNT(*) FROM nfl_players WHERE position = 'K'")
        rows_k = one(conn, """
            SELECT COUNT(*) FROM nfl_player_game_stats s
            JOIN nfl_games g ON g.id = s.game_id
            JOIN nfl_players p ON p.id = s.player_id
            WHERE p.position = 'K' AND g.season = :s
        """, s=SEASON)
        played = one(conn, "SELECT COUNT(*) FROM nfl_games "
                           "WHERE season = :s AND home_score IS NOT NULL", s=SEASON) or 0
        # Two kickers per game, give or take. Checking only for "more than
        # zero" is what let 1 stat line across 16 games read as healthy: the
        # activity filter was dropping kickers because they have no offensive
        # snaps and no passing/rushing/receiving yards, and dropping rows is
        # what that filter is for - so nothing complained.
        expected = played * 2
        print(f"  kickers on rosters: {n_k}")
        print(f"  {SEASON} kicker stat lines: {rows_k}  "
              f"(expected roughly {expected} for {played} games played)")
        if not n_k:
            problems.append("no kickers on any roster")
        elif not rows_k:
            problems.append(f"kickers exist but have no {SEASON} stat lines")
        elif played and rows_k < expected * 0.5:
            problems.append(
                f"only {rows_k} kicker stat lines for {played} games played - "
                f"expected about {expected}. Kickers are being dropped by the "
                "activity filter in process_and_load_data."
            )

        # Same plausibility test for the positions that were already working,
        # so a future filter change can't quietly delete one of them either.
        section("ROSTER-WIDE PLAUSIBILITY")
        for position, per_game in (("QB", 2), ("RB", 4), ("WR", 8), ("TE", 4)):
            n = one(conn, """
                SELECT COUNT(*) FROM nfl_player_game_stats s
                JOIN nfl_games g ON g.id = s.game_id
                JOIN nfl_players p ON p.id = s.player_id
                WHERE p.position = :pos AND g.season = :s
            """, pos=position, s=SEASON) or 0
            want = played * per_game
            flag = "" if not played or n >= want * 0.5 else "   <- LOW"
            print(f"  {position:<3} {n:>6} stat lines   (expect ~{want}){flag}")
            if played and n < want * 0.5:
                problems.append(f"{position} has {n} stat lines, expected ~{want}")

    print(f"\n{'=' * 62}")
    if problems:
        print("PROBLEMS")
        for p in problems:
            print(f"  - {p}")
        print("\nA column that is entirely NULL usually means the source feed "
              "renamed it.\nCheck the seeder's 'no source column found' warnings.")
        return 1
    print("Everything checked out.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
