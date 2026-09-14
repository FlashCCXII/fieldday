#!/usr/bin/env python3
"""
Is nflverse's depth-chart feed worth ingesting?

Run this before deciding. It needs network access and nfl_data_py, so it can't
be answered from memory or from the app's database.

Why the question is open
------------------------
The app already derives a player's role from SNAP COUNTS, which are a measured,
continuous version of the same thing. A depth chart adds value in exactly one
window: after a player joins a new team but before he has played a game for
them, where snaps say nothing yet. The Isaiah Likely case - a backup elsewhere
who arrives as a starter - is precisely that window.

Against that, published NFL depth charts are a weak source. Teams list players
alphabetically at some positions, use "OR" between names, and deliberately
obscure them; a listed WR3 routinely out-snaps the listed WR2. So the question
isn't whether the feed exists, it's whether the label predicts usage well enough
to be worth trusting for one game.

What this measures
------------------
  1. COVERAGE    - what share of skill-position player-weeks get a depth entry,
                   and whether the gsis_id needed to join to our data is there.
  2. AGREEMENT   - for players who DID play, how well depth_team predicts snap
                   share. If the listed starter isn't reliably the snap leader,
                   the label is noise.
  3. THE ACTUAL  - for players in their first game with a new team, does the
     USE CASE      depth chart know they're starting BEFORE the snaps do?
                   This is the only column that justifies the ingest.

Usage
-----
  python analysis/check_depth_charts.py                 # last 3 seasons
  python analysis/check_depth_charts.py --seasons 2024 2025 2026

ANSWER (run 2026-09, seasons 2024-2026): NOT WORTH INGESTING.
-------------------------------------------------------------
  Coverage    2024 has 11,853 skill rows. 2025 and 2026 have ZERO. The feed is
              empty for both seasons anyone would bet on.
  Agreement   The listed depth-1 player was the snap leader at his position
              78.7% of the time, and mean snap share separates cleanly by depth
              (QB1 95% vs QB2 44%, WR1 60% vs WR2 37%). So the label is
              informative in principle.
  Use case    Of 202 player-weeks that were a first game with a new team, only
              3 (1.5%) had a depth entry at all, and NONE of those was listed
              at depth 1.

  The third number is the one that decides it. The only thing a depth chart
  could add over snap counts is knowing a new arrival is starting BEFORE he has
  played - and in that exact window the feed has 1.5% coverage. It cannot
  answer the question it was being considered for.

  This script is kept so the decision can be revisited: if nflverse backfills
  2025+, rerun it rather than assuming the answer still holds.
"""

import argparse
import sys

import pandas as pd

SKILL = {"QB", "RB", "FB", "WR", "TE"}


def _col(df, *candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seasons", type=int, nargs="+", default=[2024, 2025, 2026])
    args = parser.parse_args()

    try:
        import nfl_data_py as nfl
    except ImportError:
        print("nfl_data_py is not installed. Activate the project environment first.")
        return 1

    print(f"Seasons: {args.seasons}\n")

    # --- Fetch -------------------------------------------------------------
    try:
        depth = nfl.import_depth_charts(args.seasons)
    except Exception as e:
        print(f"Could not fetch depth charts: {type(e).__name__}: {e}")
        print("If this 404s for the newest season, that alone answers the question "
              "for in-season use.")
        return 1

    print(f"depth charts: {len(depth):,} rows")
    print(f"  columns: {sorted(depth.columns.tolist())}\n")

    try:
        snaps = nfl.import_snap_counts(args.seasons)
        ids = nfl.import_ids()
    except Exception as e:
        print(f"Could not fetch snap counts / id crosswalk: {type(e).__name__}: {e}")
        return 1

    # --- 1. Coverage -------------------------------------------------------
    print("=" * 64)
    print("1. COVERAGE")
    print("=" * 64)

    gsis = _col(depth, "gsis_id", "player_gsis_id")
    pos = _col(depth, "position", "depth_position")
    week = _col(depth, "week")
    team = _col(depth, "club_code", "team")
    depth_team = _col(depth, "depth_team")

    missing = [n for n, c in
               [("gsis_id", gsis), ("position", pos), ("week", week),
                ("team", team), ("depth_team", depth_team)] if c is None]
    if missing:
        print(f"  MISSING expected columns: {missing}")
        print("  Without these the feed can't be joined to our data. Stop here.")
        return 1

    skill = depth[depth[pos].isin(SKILL)].copy()
    print(f"  skill-position rows: {len(skill):,}")
    have_id = skill[gsis].notna().sum()
    print(f"  with a gsis_id:      {have_id:,} ({have_id / max(len(skill), 1):.1%})")
    print("    (rows without one can't be joined to anything we store)")

    for season in args.seasons:
        s = skill[skill["season"] == season] if "season" in skill.columns else skill
        weeks = sorted(s[week].dropna().unique().tolist()) if len(s) else []
        print(f"  {season}: {len(s):,} rows, weeks {min(weeks) if weeks else '-'}"
              f"-{max(weeks) if weeks else '-'}")

    # --- 2. Agreement with snaps ------------------------------------------
    print()
    print("=" * 64)
    print("2. DOES depth_team PREDICT SNAP SHARE?")
    print("=" * 64)

    pfr = _col(ids, "pfr_id", "pfr_player_id")
    gid = _col(ids, "gsis_id")
    xwalk = ids[[pfr, gid]].dropna().rename(columns={pfr: "pfr_player_id", gid: "gsis_id"})

    snaps = snaps.merge(xwalk, on="pfr_player_id", how="inner")
    snaps = snaps[snaps["position"].isin(SKILL)]

    skill = skill.dropna(subset=[gsis])
    skill["_depth"] = pd.to_numeric(skill[depth_team], errors="coerce")

    merged = snaps.merge(
        skill[["season", week, team, gsis, "_depth", pos]].rename(
            columns={week: "week", team: "team", gsis: "gsis_id", pos: "dc_position"}),
        on=["season", "week", "team", "gsis_id"],
        how="left",
    )
    matched = merged["_depth"].notna().sum()
    print(f"  snap rows joined to a depth entry: {matched:,} / {len(merged):,} "
          f"({matched / max(len(merged), 1):.1%})")

    if matched == 0:
        print("  Nothing joined. The feed can't be used as-is.")
        return 1

    joined = merged[merged["_depth"].notna()].copy()
    print("\n  Mean offensive snap share by listed depth, per position:")
    print(f"    {'pos':<5}{'depth':>7}{'n':>8}{'mean snap%':>13}{'% who led':>12}")
    for position in ("QB", "RB", "WR", "TE"):
        sub = joined[joined["dc_position"] == position]
        if sub.empty:
            continue
        for d in sorted(sub["_depth"].unique())[:4]:
            rows = sub[sub["_depth"] == d]
            share = rows["offense_pct"].mean() if "offense_pct" in rows.columns else float("nan")
            print(f"    {position:<5}{int(d):>7}{len(rows):>8}{share:>12.1%}")

    # The decisive number: is the listed starter actually the snap leader?
    if "offense_pct" in joined.columns:
        leaders = (
            joined.sort_values("offense_pct", ascending=False)
            .groupby(["season", "week", "team", "dc_position"])
            .head(1)
        )
        starter_led = (leaders["_depth"] == 1).mean()
        print(f"\n  Snap leader at their position was listed DEPTH 1: {starter_led:.1%}")
        print("    Below ~75% and the label is too noisy to override measured usage.")

    # --- 3. The case that justifies ingesting ------------------------------
    print()
    print("=" * 64)
    print("3. FIRST GAME WITH A NEW TEAM (the only window snaps can't cover)")
    print("=" * 64)

    snaps_sorted = snaps.sort_values(["gsis_id", "season", "week"])
    snaps_sorted["prev_team"] = snaps_sorted.groupby("gsis_id")["team"].shift(1)
    first_games = snaps_sorted[
        snaps_sorted["prev_team"].notna()
        & (snaps_sorted["prev_team"] != snaps_sorted["team"])
    ]
    print(f"  player-weeks that are a first game with a new team: {len(first_games):,}")

    fg = first_games.merge(
        skill[["season", week, team, gsis, "_depth"]].rename(
            columns={week: "week", team: "team", gsis: "gsis_id"}),
        on=["season", "week", "team", "gsis_id"], how="left",
    )
    have = fg["_depth"].notna().sum()
    print(f"  of those, with a depth entry: {have:,} ({have / max(len(fg), 1):.1%})")

    if have and "offense_pct" in fg.columns:
        known = fg[fg["_depth"].notna()]
        listed_starter = known[known["_depth"] == 1]
        print(f"  listed as depth 1 in that first game: {len(listed_starter):,}")
        if len(listed_starter):
            print(f"    their actual snap share: {listed_starter['offense_pct'].mean():.1%}")
        others = known[known["_depth"] > 1]
        if len(others):
            print(f"    depth 2+ actual snap share: {others['offense_pct'].mean():.1%}")
        print("\n  A wide gap between those two means the depth chart genuinely knows")
        print("  something snaps don't yet. A narrow one means it doesn't, and the")
        print("  ingest isn't worth the extra feed.")

    print("\nDone. Paste the output back and we'll decide from the numbers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
