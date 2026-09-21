#!/usr/bin/env python3
"""
Does the 0.907 Questionable factor hold OUT OF SAMPLE?

WHY NOT THE USUAL FRAMEWORK

Every other model change in this project was validated by pooled MAE with a
paired bootstrap. That framework cannot answer this question, and running it
anyway would produce a confident-looking null that means nothing:

    designations cover                                4.1% of player-games
    measured effect                                   9.3%
    resulting change in POOLED MAE                    ~0.011 yards
    smallest change already dismissed as noise        0.02 yards

The adjustment is nine times below the noise floor of the instrument. A paired
bootstrap would return p ~ 0.5 whether the factor is 0.907, 1.0 or 0.5.

That is a fact about the metric, not the effect. Pooled MAE asks "does this
make the average projection better", and the answer is no, because 96% of
projections are untouched. The question that matters is "when the flag fires,
is the correction the right size", and this script asks that one.

WHAT IT DOES

Splits on TIME, not at random. The factor was measured on 2022-2025 pooled, so
re-measuring on the same rows would just recover the number by construction.
Instead it fits on the early seasons and tests on the later ones, which is the
same walk-forward discipline the backtest uses.

    fit    2022-2023   ->  a factor
    test   2024-2025   ->  does that factor reduce bias on flagged rows?

Three outcomes, and only the first justifies shipping:

    the fitted factor transfers        the effect is stable and real
    the test factor differs wildly     it was noise, or the seasons differ
    the test CI includes 1.0           there is no effect out of sample

Reports the bias on flagged rows with and without the correction, which is the
quantity the adjustment exists to fix, plus a bootstrap CI on the test-period
factor so "it transferred" is a measurement rather than an impression.

Usage:
    cd backend
    python analysis/validate_availability.py
    python analysis/validate_availability.py --fit 2022 2023 --test 2024 2025
"""

import argparse
import os
import random
import statistics
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from sqlalchemy import inspect, select  # noqa: E402

from core.availability import QUESTIONABLE_FACTOR  # noqa: E402
from database.db_updater import SessionLocal  # noqa: E402
from football.models import (  # noqa: E402
    NFLGame,
    NFLInjury,
    NFLPlayerGameStats,
)

# Only the markets the factor is actually applied to. Passing is excluded from
# the adjustment (n=56, ratio 1.091, wrong direction) and must be excluded here
# too - validating on data the feature does not touch would be measuring
# something else.
MARKETS = [("receiving_yards", "receiving"), ("rushing_yards", "rushing")]

# A player needs enough other games to have a meaningful baseline, and the
# baseline has to be big enough that a ratio means anything. A WR5 averaging
# 3 yards produces ratios of 0 and 9 with no signal in either.
MIN_OTHER_GAMES = 3
MIN_BASELINE = 10.0


def collect(session, seasons):
    """
    Ratios of actual to the player's own mean over his OTHER games that season,
    for every Questionable player-week that still produced a stat line.

    The player's own other games are the control. That removes the obvious
    confound - good players are flagged as often as bad ones, and comparing
    flagged players against the league would mostly measure who gets injured
    rather than what a designation does.
    """
    rows = session.execute(
        select(NFLPlayerGameStats.player_id, NFLGame.season, NFLGame.week,
               NFLPlayerGameStats.receiving_yards,
               NFLPlayerGameStats.rushing_yards)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .where(NFLGame.season.in_(seasons))
    ).all()

    flagged = {
        (r.player_id, r.season, r.week)
        for r in session.execute(
            select(NFLInjury.player_id, NFLInjury.season, NFLInjury.week)
            .where(NFLInjury.season.in_(seasons),
                   NFLInjury.report_status == "Questionable")
        ).all()
    }

    by_player = defaultdict(list)
    for pid, season, week, rec, rush in rows:
        by_player[(pid, int(season))].append(
            (int(week), rec or 0.0, rush or 0.0))

    out = {name: [] for _, name in MARKETS}
    for (pid, season), games in by_player.items():
        for week, rec, rush in games:
            if (pid, season, week) not in flagged:
                continue
            others = [g for g in games if g[0] != week]
            if len(others) < MIN_OTHER_GAMES:
                continue
            for idx, (_, name) in enumerate(MARKETS, start=1):
                base = statistics.mean(g[idx] for g in others)
                if base < MIN_BASELINE:
                    continue
                out[name].append(((rec, rush)[idx - 1] / base, base))
    return out


def summarise(ratios):
    """Mean ratio, standard error, and a bootstrap CI."""
    vals = [r for r, _ in ratios]
    if len(vals) < 2:
        return None
    mean = statistics.mean(vals)
    se = statistics.pstdev(vals) / (len(vals) ** 0.5)
    random.seed(20260921)
    boots = sorted(
        statistics.mean(random.choices(vals, k=len(vals))) for _ in range(2000)
    )
    return {"n": len(vals), "mean": mean, "se": se,
            "lo": boots[int(0.025 * len(boots))],
            "hi": boots[int(0.975 * len(boots))]}


def pooled(ratios_by_market):
    """Inverse-variance combination across markets, as in the original probe."""
    parts = [summarise(v) for v in ratios_by_market.values()]
    parts = [p for p in parts if p and p["se"] > 0]
    if not parts:
        return None
    w = [1 / p["se"] ** 2 for p in parts]
    mean = sum(p["mean"] * wi for p, wi in zip(parts, w)) / sum(w)
    se = (1 / sum(w)) ** 0.5
    return {"n": sum(p["n"] for p in parts), "mean": mean, "se": se,
            "lo": mean - 1.96 * se, "hi": mean + 1.96 * se}


def bias_on_flagged(ratios, factor):
    """
    Mean signed error on flagged rows, in yards, with and without correction.

    This is the quantity the adjustment exists to reduce. Expressed in yards
    rather than as a ratio so it can be read against the MAE numbers
    everything else in this project is quoted in.
    """
    raw = [base - actual_ratio * base for actual_ratio, base in ratios]
    corrected = [base * factor - actual_ratio * base
                 for actual_ratio, base in ratios]
    return (statistics.mean(raw) if raw else 0.0,
            statistics.mean(corrected) if corrected else 0.0)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fit", type=int, nargs="+", default=[2022, 2023])
    p.add_argument("--test", type=int, nargs="+", default=[2024, 2025])
    args = p.parse_args()

    session = SessionLocal()
    try:
        # Check the table EXISTS before querying it. Querying a missing table
        # raises UndefinedTable and buries the actionable instruction under
        # thirty lines of SQLAlchemy traceback - which is precisely what this
        # guard was written to prevent, and it failed at it the first time it
        # ran because it only handled the empty case.
        if not inspect(session.get_bind()).has_table("nfl_injuries"):
            print("The nfl_injuries table does not exist yet.")
            print("\nIt is created by the schema migration that runs at the")
            print("start of a seed. Run:")
            print("\n  python -m database.data_seeder --full\n")
            return 1

        if not session.execute(select(NFLInjury.id).limit(1)).first():
            print("nfl_injuries exists but is EMPTY - the availability layer")
            print("is inert and every player reads as available.")
            print("\n  python -m database.data_seeder --full\n")
            return 1

        print(f"fit   seasons {args.fit}")
        print(f"test  seasons {args.test}")

        fit = collect(session, args.fit)
        test = collect(session, args.test)

        print(f"\n{'period':<8}{'market':<12}{'n':>6}{'ratio':>9}{'SE':>8}"
              f"{'95% CI':>18}")
        print("-" * 62)
        for label, data in (("fit", fit), ("test", test)):
            for _, name in MARKETS:
                s = summarise(data[name])
                if not s:
                    print(f"{label:<8}{name:<12}{'-':>6}   too few samples")
                    continue
                print(f"{label:<8}{name:<12}{s['n']:>6}{s['mean']:>9.3f}"
                      f"{s['se']:>8.3f}   [{s['lo']:.3f}, {s['hi']:.3f}]")

        fit_p, test_p = pooled(fit), pooled(test)
        if not (fit_p and test_p):
            print("\nNot enough data in one of the periods to conclude anything.")
            return 1

        print("-" * 62)
        print(f"{'fit':<8}{'POOLED':<12}{fit_p['n']:>6}{fit_p['mean']:>9.3f}"
              f"{fit_p['se']:>8.3f}   [{fit_p['lo']:.3f}, {fit_p['hi']:.3f}]")
        print(f"{'test':<8}{'POOLED':<12}{test_p['n']:>6}{test_p['mean']:>9.3f}"
              f"{test_p['se']:>8.3f}   [{test_p['lo']:.3f}, {test_p['hi']:.3f}]")

        # --- the three questions, answered explicitly ----------------------
        print(f"\nshipped factor: {QUESTIONABLE_FACTOR}")
        print(f"fitted on {args.fit}: {fit_p['mean']:.3f}")

        print("\n1. Is there an effect at all in the test period?")
        if test_p["hi"] < 1.0:
            print(f"   YES - the test CI [{test_p['lo']:.3f}, {test_p['hi']:.3f}] "
                  "excludes 1.0.")
        else:
            print(f"   NO - the test CI [{test_p['lo']:.3f}, {test_p['hi']:.3f}] "
                  "includes 1.0.")
            print("   The effect did not reproduce out of sample. Do not ship "
                  "this; set w_availability=0.0 and say so.")

        print("\n2. Does the FITTED factor transfer to the test period?")
        if test_p["lo"] <= fit_p["mean"] <= test_p["hi"]:
            print(f"   YES - {fit_p['mean']:.3f} falls inside the test CI.")
        else:
            print(f"   NO - {fit_p['mean']:.3f} is outside the test CI. The "
                  "size of the effect is not stable across seasons.")

        print("\n3. Does correcting by the shipped factor reduce bias on "
              "flagged rows?")
        print(f"   {'market':<12}{'bias raw':>12}{'bias corrected':>17}"
              f"{'improvement':>14}")
        for _, name in MARKETS:
            if not test[name]:
                continue
            raw, corr = bias_on_flagged(test[name], QUESTIONABLE_FACTOR)
            better = abs(raw) - abs(corr)
            print(f"   {name:<12}{raw:>+12.2f}{corr:>+17.2f}{better:>+14.2f}"
                  f"  {'better' if better > 0 else 'WORSE'}")

        print("\n   (bias in yards, on flagged rows only. Pooled MAE is not "
              "shown because\n    at 4.1% coverage it cannot move - see this "
              "file's docstring.)")
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
