#!/usr/bin/env python3
"""
Measure how each market's outcomes actually scatter around its projection, and
write that out as a quantile curve the engine can use instead of a Gamma.

Why
---
The Gamma was chosen because counting stats are right-skewed and non-negative,
which is true, and it beat a symmetric normal by a wide margin on every market
tested (NFL receptions 2.7 vs 7.7 calibration error, rushing yards 1.9 vs 9.5).
It is still the wrong shape in one respect, and the backtest's residual
diagnostic says exactly where:

    RECEIVING_YARDS  n=470  sd(z)=0.981  skew=+2.20  kurtosis=14.23
                            the fitted Gamma's own skew is 2.13 - it matches
                            its kurtosis is             9.80 - it does not

Mean, variance and skew are right; the tails are too thin. That is worth
fixing rather than tolerating, because the damage lands in the 80-100%
buckets, which is precisely where any "highest edge" ranking would look. Those
buckets hit 73.2% and 87.6% against stated 85% and 95%.

Four other explanations were tested and rejected first - see
core/residual_model.py for the list. Rather than pick a fifth distribution
family and hope, this reads the shape off the data.

What it does
------------
Rebuilds every projection walk-forward exactly as the backtest does, collects
z = (actual - projected) / sd per market, and stores the quantiles.

    python analysis/fit_residuals.py --league nfl
    python analysis/fit_residuals.py --league nfl --league nba --games 1200

Writes backend/data/residual_fits.json. Re-run after a model change: the
curve describes the residuals of a SPECIFIC configuration, so a change to the
projection itself invalidates it. The file records the git revision and date
it was produced for that reason.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import date

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()

from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from basketball.projection_engine import (  # noqa: E402
    VALID_STATS, ProjectionConfig, project_player_stat,
)
from football.projection_engine import (  # noqa: E402
    NFL_VALID_PLAYER_STATS, NFLProjectionConfig, project_nfl_player_stat,
)
from analysis.backtest import (  # noqa: E402
    MIN_PRIOR_GAMES, collect_nfl_samples, collect_samples,
    nfl_prior_count, prior_game_count,
)

# Quantiles stored per market. 101 points = one per percentage point, which
# resolves the 80-100% region that matters here without storing every sample.
N_QUANTILES = 101

# Below this the market's own curve is noisier than the Gamma it replaces.
# Mirrors residual_model.MIN_SAMPLES - both are stated because a fit written
# below the threshold would be silently ignored at read time, which is a
# confusing way to discover the sample was too small.
MIN_SAMPLES = 200


def quantiles_of(values, count=N_QUANTILES):
    """Evenly spaced quantiles, index i at p = i / (count - 1)."""
    ordered = sorted(values)
    if len(ordered) < 2:
        return list(ordered)
    out = []
    for i in range(count):
        pos = i / (count - 1) * (len(ordered) - 1)
        lo = int(pos)
        hi = min(lo + 1, len(ordered) - 1)
        frac = pos - lo
        out.append(ordered[lo] * (1 - frac) + ordered[hi] * frac)
    return out


def prune_degenerate(pairs, min_fraction):
    """
    Drop samples whose projection is too small for z to carry information.

    The problem, concretely. `dispersion()` floors a projection's sd at
    sqrt(mean), which is sensible for a real count and meaningless at the
    bottom of a roster. A fifth receiver projected for 0.2 yards gets an sd of
    0.45, so a single 25-yard catch is a z of FIFTY-FIVE. Two or three of
    those own every moment of the pooled distribution:

        RECEIVING_YARDS  unpruned   n=616  sd=1.585  skew=+12.42  kurt=234.89

    A kurtosis of 235 at n=616 needs only one sample near z=20. It is not a
    statement about how receivers scatter; it is a statement about dividing by
    a number close to zero.

    The rule is scale-relative rather than absolute, because 5 yards and 5
    receptions are different quantities: keep samples whose projection is at
    least `min_fraction` of the market's own median projection.

    This is NOT outlier-trimming to make the curve look tidy - a genuine
    150-yard game from a receiver projected for 20 is a z of 9, survives this
    filter, and SHOULD, because fat tails are the thing being measured. What's
    removed is the regime where the denominator is an artifact.
    """
    if not pairs:
        return [], 0, None
    projections = sorted(p for _, p in pairs)
    median = projections[len(projections) // 2]
    if median <= 0:
        return [z for z, _ in pairs], 0, median
    floor = median * min_fraction
    kept = [z for z, p in pairs if p >= floor]
    return kept, len(pairs) - len(kept), floor


def moments(values):
    mean = statistics.mean(values)
    sd = statistics.pstdev(values)
    if sd <= 0:
        return mean, sd, 0.0, 0.0
    skew = sum(((v - mean) / sd) ** 3 for v in values) / len(values)
    kurtosis = sum(((v - mean) / sd) ** 4 for v in values) / len(values)
    return mean, sd, skew, kurtosis


def collect_z(db, league, games, wanted=None):
    """z = (actual - projected) / sd for every market in a league."""
    by_market = defaultdict(list)

    if league == "nfl":
        raw = collect_nfl_samples(db, games)
        samples = [
            (s, g, opp) for s, g, opp in raw
            if nfl_prior_count(db, s.player_id, g.game_date) >= MIN_PRIOR_GAMES
        ]
        stats = NFL_VALID_PLAYER_STATS
        project, config = project_nfl_player_stat, NFLProjectionConfig()
    else:
        rows = collect_samples(db, games)
        samples = [
            (s, g, None) for s, g in rows
            if prior_game_count(db, s.player_id, g.game_date) >= MIN_PRIOR_GAMES
        ]
        stats = VALID_STATS
        project, config = project_player_stat, ProjectionConfig()

    if wanted:
        requested = {m.upper() for m in wanted}
        stats = {k: v for k, v in stats.items() if k.upper() in requested}
        unknown = requested - {k.upper() for k in stats}
        if unknown:
            print(f"  (no such market: {', '.join(sorted(unknown))})")

    print(f"  {len(samples)} usable samples, {len(stats)} markets "
          f"(~{len(samples) * len(stats):,} projections)")

    for market, stat_col in stats.items():
        # Printed BEFORE the work, and flushed, because each market is
        # thousands of database round-trips and a silent terminal for minutes
        # is indistinguishable from a hang. It was, the first time this ran.
        print(f"    {market:<24} ", end="", flush=True)
        kept = 0
        for i, (stat_row, game, opponent_id) in enumerate(samples):
            if opponent_id is None:
                opponent_id = game.away_team_id if stat_row.is_home else game.home_team_id
            try:
                result = project(
                    db, stat_row.player_id, opponent_id, stat_col,
                    bool(stat_row.is_home), as_of=game.game_date, config=config,
                )
            except Exception:
                continue
            if not result or result.get("recent_avg", 0) <= 0:
                continue
            sd = result.get("sd") or 0
            if sd <= 0:
                continue
            actual = getattr(stat_row, stat_col, 0) or 0
            # Keep the projection alongside z: the scale of the projection is
            # what decides whether z means anything at all. See prune_degenerate.
            by_market[market].append(
                ((actual - result["projected"]) / sd, result["projected"])
            )
            kept += 1

            # Most markets apply to one position group, so a receiver's
            # FIELD_GOALS_MADE is filtered out above - but only AFTER a full
            # projection has been built and thrown away. Bailing once it's
            # clear a market can't reach the threshold skips thousands of
            # those. Checked late enough (a third of the way) that a market
            # with a genuine chance is never cut.
            if i > len(samples) // 3 and kept < MIN_SAMPLES * (i / len(samples)) * 0.5:
                print(f"n={kept} of {i} - too sparse, stopping early", flush=True)
                break
        else:
            print(f"n={kept}", flush=True)

    return by_market


def git_revision():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL
        ).decode().strip()
    except Exception:
        return "unknown"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--league", action="append", choices=("nba", "nfl"),
                        default=None)
    parser.add_argument("--games", type=int, default=600)
    parser.add_argument("--out", default=None)
    parser.add_argument("--min-projection", type=float, default=0.25,
                        dest="min_projection",
                        help="Drop samples whose projection is below this "
                             "fraction of the market median. Below that the sd "
                             "is dispersion()'s sqrt(mean) floor rather than a "
                             "measurement, and z is dominated by dividing by "
                             "nearly zero. 0 disables.")
    parser.add_argument("--markets", action="append", default=None,
                        help="Limit to these markets (repeatable). Without it "
                             "every market is fitted, which is thousands of "
                             "projections each and mostly wasted on markets "
                             "that can't reach the sample threshold.")
    args = parser.parse_args()

    leagues = args.league or ["nfl", "nba"]
    out_path = args.out or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data", "residual_fits.json",
    )

    try:
        run_migrations(engine)
    except Exception as exc:
        print(f"  (schema check failed: {type(exc).__name__}: {exc})")

    db = SessionLocal()
    markets = {}
    try:
        for league in leagues:
            print(f"\n{league.upper()}")
            collected = collect_z(db, league, args.games, args.markets)
            print(f"\n  {'market':<24}{'n':>6}{'sd':>7}{'skew':>8}{'kurt':>9}"
                  f"{'dropped':>9}   status")
            for market, pairs in sorted(collected.items()):
                raw = [z for z, _ in pairs]
                zs, dropped, floor = prune_degenerate(pairs, args.min_projection)

                if len(raw) > 3 and dropped:
                    # Show what the degenerate samples were doing, because the
                    # difference is usually not subtle and a silently cleaned
                    # number looks like the measurement was simply fine.
                    _, raw_sd, raw_skew, raw_kurt = moments(raw)
                    print(f"    {market:<24}{len(raw):>6}{raw_sd:>7.3f}"
                          f"{raw_skew:>+8.2f}{raw_kurt:>9.2f}{'':>9}   before pruning")

                mean, sd, skew, kurtosis = moments(zs) if len(zs) > 3 else (0, 0, 0, 0)
                status = "fitted" if len(zs) >= MIN_SAMPLES else "SKIPPED (too few)"
                print(f"    {market:<24}{len(zs):>6}{sd:>7.3f}{skew:>+8.2f}"
                      f"{kurtosis:>9.2f}{dropped:>9}   {status}")
                if len(zs) < MIN_SAMPLES:
                    continue
                markets[market] = {
                    "n": len(zs),
                    "mean": round(mean, 4),
                    "sd": round(sd, 4),
                    "skew": round(skew, 4),
                    "kurtosis": round(kurtosis, 4),
                    "quantiles": [round(q, 4) for q in quantiles_of(zs)],
                }
    finally:
        db.close()

    if not markets:
        print("\nNothing met the sample threshold - no file written.")
        return 1

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as fh:
        json.dump({
            # Provenance matters more than usual here: these quantiles describe
            # the residuals of one model configuration. Change the projection
            # and they describe something that no longer exists.
            "generated": date.today().isoformat(),
            "revision": git_revision(),
            "games_sampled": args.games,
            "min_projection_fraction": args.min_projection,
            "leagues": leagues,
            "markets": markets,
        }, fh, indent=2)

    print(f"\nWrote {len(markets)} market fits to {out_path}")
    print("Re-run this after ANY change to the projection engine - the curve "
          "describes that configuration's residuals, not the model in general.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
