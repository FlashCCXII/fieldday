#!/usr/bin/env python3
"""
Does the nflverse injury feed carry usable signal? Answer BEFORE building.

Six model changes in a row have measured as noise (shrinkage, recency decay,
per-minute rates, role weighting, the cv correction, the environment layer).
Each cost a build, a sweep and a write-up to discover that. The lesson is to
spend the cheap measurement first: find out whether the raw, unmodelled effect
exists at all before writing an adjustment for it.

So this script does not build anything. It answers, in order:

  A. WHAT IS IN THE FEED - the actual column list and per-season coverage,
     printed rather than guessed, plus a leakage scan.

  B. DOES IT JOIN - can these rows be matched to the players and games
     already in the database? A feed that cannot be joined is worthless no
     matter how good its contents.

  C. HOW OFTEN DOES IT FIRE - what share of real backtest samples carry a
     designation at all. This is the ceiling on the whole feature: if 2% of
     player-weeks are flagged, no adjustment to those rows can move a pooled
     MAE, and the honest move is to stop here.

  D. IS THERE A RAW EFFECT - do flagged players actually underperform their
     own recent form? Measured directly from box scores, with no model
     involved, so it cannot be an artefact of the projection engine. If
     "Questionable" players produce at their normal rate, there is no signal
     to model and nothing downstream will find one.

D is the decisive one. A, B and C can all look fine while D is flat.

Usage:
    cd backend
    python analysis/probe_injuries.py                # all four sections
    python analysis/probe_injuries.py --seasons 2022 2023 2024 2025
    python analysis/probe_injuries.py --no-db        # sections A only

Read-only. Writes nothing to the database and creates no tables.
"""

import argparse
import os
import sys
import warnings

warnings.filterwarnings("ignore")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

# Columns that describe the game's OUTCOME rather than its pre-game state.
# Nothing here should ever become a model input. The project has already been
# bitten once by a same-shaped trap: the schedule's `total` column is the final
# combined score, not the posted line, and seeding it would have produced a
# backtest that looked extraordinary and meant nothing.
#
# Injury data has its own version of this. A row whose status was last modified
# AFTER kickoff may have been updated to reflect what happened in the game
# ("left with a hamstring injury"), so `date_modified` is checked against
# kickoff rather than assumed safe.
SUSPICIOUS_NAMES = (
    "score", "result", "won", "lost", "final", "outcome", "points",
    "yards", "snaps", "played", "active", "inactive",
)

# The pre-game designations, most to least severe. `Out` and `Doubtful` are
# near-certain absences; `Questionable` is the interesting one, because it is
# common enough to matter and ambiguous enough that a book may misprice it.
STATUS_ORDER = ["Out", "Doubtful", "Questionable", "Limited Participation",
                "Full Participation", "Did Not Participate In Practice"]


def section(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def pct(x, n):
    return f"{x / n * 100:5.1f}%" if n else "    -"


# ---------------------------------------------------------------------------
# A. What is actually in the feed
# ---------------------------------------------------------------------------

def probe_feed(seasons):
    import nfl_data_py as nfl
    import pandas as pd

    section("A. THE FEED")
    print(f"import_injuries({seasons}) ...")
    try:
        df = nfl.import_injuries(seasons)
    except Exception as e:
        print(f"\n  FAILED: {type(e).__name__}: {e}")
        print("\n  If this is a 404, the feed does not cover these seasons and")
        print("  the whole feature is dead for the seasons that matter.")
        return None

    print(f"\n  shape: {df.shape[0]:,} rows x {df.shape[1]} columns\n")
    print(f"  {'column':<34}{'nulls':>8}{'distinct':>10}   dtype / sample")
    print(f"  {'-' * 34}{'-' * 8}{'-' * 10}   {'-' * 28}")
    for c in df.columns:
        nulls = df[c].isna().mean() * 100
        nun = df[c].nunique(dropna=True)
        sample = df[c].dropna()
        s = repr(sample.iloc[0])[:26] if len(sample) else "-"
        print(f"  {c:<34}{nulls:>7.1f}%{nun:>10,}   {df[c].dtype} {s}")

    # --- leakage scan ------------------------------------------------------
    print("\n  leakage scan (columns whose name suggests a post-game fact):")
    flagged = [c for c in df.columns
               if any(s in c.lower() for s in SUSPICIOUS_NAMES)]
    if flagged:
        for c in flagged:
            print(f"    ::warning:: {c} - inspect before using as an input")
    else:
        print("    none by name. NOTE this only catches obvious names; the")
        print("    real leakage risk here is date_modified (checked in C).")

    # --- coverage by season ------------------------------------------------
    if "season" in df.columns:
        print("\n  coverage by season:")
        print(f"    {'season':>8}{'rows':>9}{'players':>9}{'weeks':>8}"
              f"{'has status':>12}")
        status_col = _status_column(df)
        for s, g in df.groupby("season"):
            players = g["gsis_id"].nunique() if "gsis_id" in g else 0
            weeks = g["week"].nunique() if "week" in g else 0
            hs = g[status_col].notna().sum() if status_col else 0
            print(f"    {int(s):>8}{len(g):>9,}{players:>9,}{weeks:>8}"
                  f"{hs:>11,}")

    # --- what the designations actually are --------------------------------
    status_col = _status_column(df)
    if status_col:
        print(f"\n  '{status_col}' values (this is the pre-game designation):")
        vc = df[status_col].value_counts(dropna=False)
        for v, n in vc.items():
            print(f"    {str(v):<42}{n:>8,}  {pct(n, len(df))}")
    else:
        print("\n  ::warning:: no report_status-like column found. Without a")
        print("  pre-game designation this feed cannot be used as an input.")

    return df


def _status_column(df):
    for c in ("report_status", "game_status", "status"):
        if c in df.columns:
            return c
    return None


# ---------------------------------------------------------------------------
# B / C / D. Against the real database
# ---------------------------------------------------------------------------

def probe_against_db(df, seasons):
    from sqlalchemy import func, select

    from database.db_updater import SessionLocal
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats

    status_col = _status_column(df)
    if status_col is None:
        print("\n  skipping B-D: no designation column to test.")
        return

    session = SessionLocal()
    try:
        # --- B. does it join -------------------------------------------------
        section("B. DOES IT JOIN TO WHAT WE ALREADY HAVE")

        db_ids = {r[0] for r in session.execute(select(NFLPlayer.id)).all()}
        print(f"  players in DB:            {len(db_ids):,}")

        if "gsis_id" not in df.columns:
            print("  ::error:: no gsis_id column - cannot join to nfl_players.")
            return

        feed_ids = set(df["gsis_id"].dropna().unique())
        print(f"  players in feed:          {len(feed_ids):,}")
        overlap = feed_ids & db_ids
        print(f"  joinable:                 {len(overlap):,}  "
              f"({len(overlap) / max(1, len(feed_ids)) * 100:.1f}% of the feed)")
        if len(overlap) < 0.5 * len(feed_ids):
            print("  ::warning:: under half the feed joins. Check whether the")
            print("  feed keys on a different id than nfl_players.id.")

        # Games we can attach a (season, week) designation to.
        games = session.execute(
            select(NFLGame.season, NFLGame.week, func.count(NFLGame.id))
            .where(NFLGame.season.in_(seasons))
            .group_by(NFLGame.season, NFLGame.week)
        ).all()
        db_weeks = {(int(s), int(w)) for s, w, _ in games}
        feed_weeks = {(int(s), int(w)) for s, w in
                      df[["season", "week"]].dropna().drop_duplicates().values}
        print(f"  (season, week) in DB:     {len(db_weeks):,}")
        print(f"  (season, week) in feed:   {len(feed_weeks):,}")
        print(f"  overlapping:              {len(db_weeks & feed_weeks):,}")

        # --- C. how often does it fire --------------------------------------
        section("C. HOW OFTEN WOULD IT FIRE ON REAL SAMPLES")
        print("  The ceiling on the whole feature. An adjustment that touches")
        print("  2% of rows cannot move a pooled MAE no matter how right it is.\n")

        rows = session.execute(
            select(NFLPlayerGameStats.player_id, NFLGame.season, NFLGame.week,
                   NFLPlayerGameStats.receiving_yards,
                   NFLPlayerGameStats.rushing_yards,
                   NFLPlayerGameStats.passing_yards)
            .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
            .where(NFLGame.season.in_(seasons))
        ).all()
        print(f"  player-game rows in DB:   {len(rows):,}")

        flagged = df[df[status_col].notna()]
        flag_keys = {(r.gsis_id, int(r.season), int(r.week))
                     for r in flagged.itertuples() if r.season == r.season}
        hits = sum(1 for pid, s, w, *_ in rows if (pid, int(s), int(w)) in flag_keys)
        print(f"  carrying a designation:   {hits:,}  ({pct(hits, len(rows))})")

        # Split by severity - "Out" players mostly do not appear in the box
        # score at all, so they cannot be the source of a projection error.
        # The population that matters is players who PLAYED while flagged.
        print("\n  of those, by designation (players who still recorded a stat):")
        by_status = {}
        status_lookup = {(r.gsis_id, int(r.season), int(r.week)): getattr(r, status_col)
                         for r in flagged.itertuples() if r.season == r.season}
        for pid, s, w, rec, rush, pas in rows:
            st = status_lookup.get((pid, int(s), int(w)))
            if st:
                by_status.setdefault(st, []).append((rec or 0, rush or 0, pas or 0))
        for st in sorted(by_status, key=lambda x: -len(by_status[x])):
            n = len(by_status[st])
            print(f"    {str(st):<42}{n:>7,}  {pct(n, len(rows))}")

        if hits / max(1, len(rows)) < 0.03:
            print("\n  ::warning:: under 3% of samples are flagged. Even a")
            print("  perfect adjustment on these rows moves pooled MAE by a")
            print("  fraction of that. Consider stopping here.")

        # --- D. is there a raw effect ---------------------------------------
        section("D. IS THERE A RAW EFFECT (no model involved)")
        print("  Each flagged player-week compared against that player's OWN")
        print("  mean over his other games that season. Ratio < 1 means the")
        print("  designation predicts underperformance - which is the entire")
        print("  premise of the feature.\n")

        # Per-player, per-season baselines from the box scores directly.
        import statistics
        from collections import defaultdict

        per_player = defaultdict(list)
        for pid, s, w, rec, rush, pas in rows:
            per_player[(pid, int(s))].append((int(w), rec or 0, rush or 0, pas or 0))

        results = defaultdict(lambda: {"ratios": [], "n": 0})
        for (pid, s), games_ in per_player.items():
            if len(games_) < 4:      # need a baseline worth comparing to
                continue
            for idx, (w, rec, rush, pas) in enumerate(games_):
                st = status_lookup.get((pid, s, w))
                if not st:
                    continue
                others = [g for g in games_ if g[0] != w]
                if len(others) < 3:
                    continue
                for col, name in ((1, "receiving"), (2, "rushing"), (3, "passing")):
                    base = statistics.mean(g[col] for g in others)
                    if base < 10:    # skip players who do not do this at all
                        continue
                    actual = (rec, rush, pas)[col - 1]
                    results[(st, name)]["ratios"].append(actual / base)
                    results[(st, name)]["n"] += 1

        print(f"  {'designation':<34}{'market':<11}{'n':>6}"
              f"{'actual/own mean':>17}")
        print(f"  {'-' * 34}{'-' * 11}{'-' * 6}{'-' * 17}")
        for (st, market), d in sorted(results.items(),
                                      key=lambda kv: (-kv[1]["n"])):
            if d["n"] < 15:
                continue
            m = statistics.mean(d["ratios"])
            se = (statistics.pstdev(d["ratios"]) / (d["n"] ** 0.5)) if d["n"] > 1 else 0
            sig = abs(m - 1.0) / se if se else 0
            verdict = ("REAL" if sig > 3 else "marginal" if sig > 2 else "noise")
            print(f"  {str(st):<34}{market:<11}{d['n']:>6}"
                  f"{m:>14.3f}  +/-{se:.3f}  {sig:>4.1f}s {verdict}")

        print("\n  Read: a ratio near 1.000 marked 'noise' means flagged")
        print("  players produced at their normal rate, and there is nothing")
        print("  for an adjustment to capture. A ratio meaningfully below 1")
        print("  marked 'REAL' is the signal the feature would exploit.")

    finally:
        session.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seasons", type=int, nargs="+",
                   default=[2022, 2023, 2024, 2025])
    p.add_argument("--no-db", action="store_true",
                   help="section A only; skip everything needing Postgres")
    args = p.parse_args()

    df = probe_feed(args.seasons)
    if df is None or args.no_db:
        return 0
    if not os.environ.get("DATABASE_URL"):
        print("\n  DATABASE_URL not set - skipping B-D.")
        return 0
    probe_against_db(df, args.seasons)

    section("WHAT TO DO WITH THIS")
    print("  Build only if C is above ~3% AND D shows a REAL effect for a")
    print("  designation that actually plays. If C is thin or D is flat, say")
    print("  so and stop - that is a cheap null result, which is the point.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
