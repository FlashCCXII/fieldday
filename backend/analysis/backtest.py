#!/usr/bin/env python3
"""
Walk-forward backtest for NBA player projections.

For every player-game in a holdout window the projection is rebuilt using ONLY
games that finished before it (`as_of`), then compared to what happened.

Measures two separate things:

  Accuracy    - MAE / RMSE / bias, with a PAIRED BOOTSTRAP against the
                baseline config. Raw MAE deltas of 0.03 on n=400 are noise;
                the bootstrap says whether a difference is real.
  Calibration - lines are swept across a range around each projection so the
                probability buckets are populated from ~10% to ~90%. (An
                earlier version used the projection itself as the line, which
                pins every prediction near 50% and can't measure calibration
                anywhere else.)

Usage
-----
  python analysis/backtest.py --stat pts --sweep
  python analysis/backtest.py --stat pts --stat reb --games 800
"""

import argparse
import math
import os
import random
import statistics
import sys
from collections import defaultdict

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import desc, func
from dotenv import load_dotenv

load_dotenv()

from analysis.error_concentration import (  # noqa: E402
    concentration_verdict,
    error_concentration,
)
from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from basketball.models import Game, PlayerGameStats  # noqa: E402
from basketball.projection_engine import (  # noqa: E402
    VALID_STATS,
    ProjectionConfig,
    project_player_stat,
)
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from football.projection_engine import (  # noqa: E402
    NFL_VALID_PLAYER_STATS,
    NFLProjectionConfig,
    project_nfl_player_stat,
)
from core.projection_math import early_exit_flags, over_probability  # noqa: E402

MIN_PRIOR_GAMES = 8

# Lines probed per sample, as multiples of the projection's sd. Spreads the
# predicted probabilities across the full 0-100% range.
LINE_OFFSETS = (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5)


def collect_samples(db, limit, min_minutes=10.0):
    return (
        db.query(PlayerGameStats, Game)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(PlayerGameStats.minutes_played >= min_minutes)
        .order_by(desc(Game.game_date))
        .limit(limit)
        .all()
    )


def prior_game_count(db, player_id, as_of):
    return (
        db.query(PlayerGameStats)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(
            PlayerGameStats.player_id == player_id,
            PlayerGameStats.minutes_played > 0,
            Game.game_date < as_of,
        )
        .count()
    )


WINDY_MPH = 15.0


def collect_nfl_samples(db, limit, mode="recent", seed=0):
    """
    NFL player-games paired with the opponent they faced.

    `mode` decides WHICH player-games:

      recent  newest first (the original behaviour). NOTE what that means:
              an NFL game has ~40 stat rows, so --games 800 is about 60 GAMES,
              i.e. the last three or four weeks. Every sweep run this way was
              measured on a handful of weeks from one season - fine for a
              quick check, thin for anything that varies by game (weather,
              Vegas lines, opponent).
      spread  a seeded random sample across every seeded season. Same size,
              far more games and conditions. Walk-forward still holds: each
              sample is projected using only games before its own date.
      windy   outdoor games above WINDY_MPH only - the one place the wind
              term can act. Measures wind directly instead of diluting it in
              a sample where it is the identity for ~95% of rows.

    Home/away comes from the per-game team_abbr; rows where it doesn't match
    either side are skipped rather than guessed at.
    """
    base = (
        db.query(NFLPlayerGameStats, NFLGame, NFLPlayer.team_abbr)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .join(NFLPlayer, NFLPlayerGameStats.player_id == NFLPlayer.id)
    )
    if mode == "windy":
        base = base.filter(
            NFLGame.wind > WINDY_MPH,
            func.lower(func.coalesce(NFLGame.roof, "")).notin_(("dome", "closed")),
        )

    if mode in ("spread", "windy"):
        ids_q = db.query(NFLPlayerGameStats.id).join(
            NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        if mode == "windy":
            ids_q = ids_q.filter(
                NFLGame.wind > WINDY_MPH,
                func.lower(func.coalesce(NFLGame.roof, "")).notin_(("dome", "closed")),
            )
        ids = sorted(i for (i,) in ids_q.all())
        random.Random(seed).shuffle(ids)
        # Over-draw, as recent mode does, because some rows are skipped below.
        chosen = ids[: limit * 3]
        order = {i: n for n, i in enumerate(chosen)}
        rows = base.filter(NFLPlayerGameStats.id.in_(chosen)).all()
        rows.sort(key=lambda r: order[r[0].id])
    else:
        rows = base.order_by(desc(NFLGame.game_date)).limit(limit * 3).all()
    abbr_to_id = dict(db.query(NFLTeam.team_abbr, NFLTeam.id).all())

    samples = []
    for stat_row, game, current_abbr in rows:
        # Per-game team where available, else the player's current team.
        player_abbr = getattr(stat_row, "team_abbr", None) or current_abbr
        if player_abbr == game.home_team_abbr:
            is_home, opp_abbr = True, game.away_team_abbr
        elif player_abbr == game.away_team_abbr:
            is_home, opp_abbr = False, game.home_team_abbr
        else:
            continue
        opponent_id = abbr_to_id.get(opp_abbr)
        if opponent_id is None:
            continue
        stat_row.is_home = is_home
        samples.append((stat_row, game, opponent_id))
        if len(samples) >= limit:
            break
    return samples


def nfl_prior_count(db, player_id, as_of):
    return (
        db.query(NFLPlayerGameStats)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .filter(NFLPlayerGameStats.player_id == player_id, NFLGame.game_date < as_of)
        .count()
    )


# A projection is "role-affected" if the player moved teams inside the window,
# or is currently playing materially more/less than he did across it. These are
# the only samples the movement adjustments can change; averaged over everyone
# else the effect is diluted to nothing, which is how a real improvement gets
# mistaken for noise.
USAGE_SHIFT_THRESHOLD = 0.25  # +/- 25% off the window's own average


def is_role_affected(result) -> bool:
    if result.get("team_changed"):
        return True
    shift = result.get("usage_shift")
    return shift is not None and abs(shift - 1.0) > USAGE_SHIFT_THRESHOLD


def run(db, samples, stat_col, config, label, skewed=True, project=None, subset=None,
        min_projection=0.25, market=None, split_positions=False):
    """
    `subset` optionally filters on the PROJECTION RESULT, not the sample, so a
    slice like "only players who changed role" is decided by what the engine
    actually saw at `as_of` rather than by hindsight.
    """
    errors, actuals, sds, keys = [], [], [], []
    collected = []
    # An adjustment that silently does nothing looks exactly like an adjustment
    # that doesn't help. Tracking what it actually applied is what separates
    # them - the first NFL defence sweep returned identical numbers for every
    # parameter because the columns it read were NULL, and nothing said so.
    multipliers, no_data = [], 0
    positions = {}
    calibration = defaultdict(lambda: {"n": 0, "hits": 0})

    project = project or project_player_stat
    for stat_row, game, opponent_id in samples:
        if opponent_id is None:
            opponent_id = game.away_team_id if stat_row.is_home else game.home_team_id
        result = project(
            db, stat_row.player_id, opponent_id, stat_col,
            bool(stat_row.is_home), as_of=game.game_date, config=config,
        )
        if result is None:
            continue
        # Skip players who simply don't accumulate this stat (a lineman's
        # receiving yards), which would otherwise flood the sample with zeros.
        if result["recent_avg"] <= 0:
            continue
        if subset is not None and not subset(result):
            continue

        if "defense_multiplier" in result:
            multipliers.append(result["defense_multiplier"])
            if result.get("defense_samples", 0) == 0:
                no_data += 1

        actual = getattr(stat_row, stat_col, 0) or 0
        projected, sd = result["projected"], result["sd"]
        collected.append((projected, sd, actual, stat_row.id))
        if split_positions:
            # The same split for every config (WR1 vs WR2+ from pre-game
            # target baselines), so bias by position compares like with like.
            from football import defense_vs_position as dvp
            pos = result.get("position")
            positions[stat_row.id] = (dvp.table(db, game.game_date).bucket_of(stat_row.player_id, pos, game.game_date)
                                      if pos == "WR" else pos) or "?"

    # --- Drop samples whose projection is too small to say anything --------
    #
    # `recent_avg > 0` admits the bottom of a roster, and dispersion() floors
    # sd at sqrt(mean), so a fifth receiver projected for 0.2 yards gets an sd
    # of 0.45 - one 25-yard catch is a z of FIFTY-FIVE. Three such rows in 616
    # took RECEIVING_YARDS' measured kurtosis from 6.1 to 234.9, and a
    # conclusion was drawn from the 234.9 version.
    #
    # Done here rather than only in the fitter so the calibration table and
    # the residual moments describe the SAME population. When they didn't,
    # they told contradictory stories and there was no way to tell which.
    if collected and min_projection > 0:
        ordered = sorted(p for p, _, _, _ in collected)
        median_projection = ordered[len(ordered) // 2]
        floor = median_projection * min_projection
        before = len(collected)
        collected = [c for c in collected if c[0] >= floor]
        dropped = before - len(collected)
    else:
        dropped = 0

    for projected, sd, actual, row_id in collected:
        errors.append(projected - actual)
        actuals.append(actual)
        sds.append(sd)
        keys.append(row_id)

        for offset in LINE_OFFSETS:
            line = round((projected + offset * sd) * 2) / 2
            if line <= 0:
                continue
            # `market` routes through the fitted empirical curve when one
            # exists. Left None by default so the sweep stays a clean
            # control against the Gamma - otherwise the thing being
            # measured and the thing being tested are the same object.
            p_over = over_probability(projected, sd, line, skewed=skewed,
                                      market=market)
            bucket = min(9, max(0, int(p_over * 10)))
            calibration[bucket]["n"] += 1
            calibration[bucket]["hits"] += 1 if actual > line else 0

    if not errors:
        print(f"  {label}: no usable samples")
        return None

    abs_errors = [abs(e) for e in errors]

    # Expected MAE if the projection were the TRUE mean and outcomes were
    # drawn from the player's own dispersion. This is the floor no amount of
    # reweighting can beat using box-score data alone.
    #
    # Divide out sd_inflation: it widens the predictive distribution for
    # calibration purposes but says nothing about the true game-to-game
    # variance. Leaving it in inflated the floor by the same factor, which is
    # how a config ended up scoring BELOW its own supposed floor.
    #
    # The 0.7979 is sqrt(2/pi) = E|X-mu|/sigma for a NORMAL. These stats are
    # modelled as Gamma, where the ratio is lower - measured by simulation:
    #
    #     shape k    mean/sd    E|X-mu|/sigma
    #        0.8       0.89        0.722   (-9.5% vs normal)
    #        1.5       1.23        0.756   (-5.3%)
    #        5.0       2.23        0.785   (-1.6%)
    #
    # so using the normal constant OVERSTATES the floor, by most for the most
    # skewed markets. Matching the moments to a Gamma removes a bias that
    # otherwise lets a config appear to beat an unbeatable bound - which is
    # not a triumph, just a wrong bound. Falls back to the normal constant
    # when the moments don't admit a Gamma.
    inflation = getattr(config, "sd_inflation", 1.0) or 1.0
    noise_floor = None
    if sds:
        sigma = statistics.mean(sds) / inflation
        mean_actual_for_floor = statistics.mean(actuals) if actuals else 0.0
        ratio = 0.7979
        if mean_actual_for_floor > 0 and sigma > 0:
            k = (mean_actual_for_floor / sigma) ** 2
            # E|X-mu|/sigma for a Gamma(k, theta):
            #
            #   E|X-mu| = 2 * k^k * e^-k / Gamma(k) * theta
            #   sigma   = sqrt(k) * theta
            #   ratio   = 2 * k^k * e^-k / (Gamma(k) * sqrt(k))
            #
            # Note the DIVISION by sqrt(k). Multiplying instead is right only
            # at k=1, where sqrt(k)=1 - so it validates perfectly against
            # simulation at exactly one point and is badly wrong either side
            # (0.578 vs a true 0.722 at k=0.8). Checked across k=0.8..12.
            try:
                ratio = min(
                    0.7979,
                    2 * math.exp(k * math.log(k) - k - math.lgamma(k)) / (k ** 0.5),
                )
            except (ValueError, OverflowError):
                ratio = 0.7979
        noise_floor = sigma * ratio

    # Standardised residuals, z = (actual - projected) / sd.
    #
    # This is the diagnostic that separates the two reasons a market can be
    # badly calibrated in the tails while its overall spread looks right:
    #
    #   sd(z) ~ 1 but kurtosis >> 3   the predictive SHAPE is wrong - the
    #                                 distribution family has thin tails and
    #                                 no amount of sd inflation fixes it,
    #                                 because inflating overshoots the middle
    #                                 while still undershooting the extremes.
    #
    #   sd(z) varies by projection    HETEROGENEITY - some players are far
    #                                 more volatile than their own history
    #                                 suggests. Each player may be modelled
    #                                 fine while the POOLED tails come out
    #                                 fat, purely from mixing.
    #
    # Worth measuring rather than guessing: RECEIVING_YARDS is 3x worse in the
    # top buckets than the other three NFL markets, and two plausible
    # explanations for it (busts, compound catch x yards-per-catch) were both
    # tested and neither reproduced the size of the effect.
    residuals = None
    if sds and errors:
        z = [(-e) / s for e, s in zip(errors, sds) if s > 0]  # errors are proj-actual
        if len(z) > 3:
            z_mean = statistics.mean(z)
            z_sd = statistics.pstdev(z)
            if z_sd > 0:
                m4 = sum(((v - z_mean) / z_sd) ** 4 for v in z) / len(z)
                m3 = sum(((v - z_mean) / z_sd) ** 3 for v in z) / len(z)
            else:
                m4 = m3 = float("nan")
            # Same, split by projection size, to expose heterogeneity: if the
            # big-projection players are the volatile ones, sd(z) climbs
            # across these buckets.
            #
            # Split on the PROJECTION, not the actual. Sorting by actual puts
            # every large residual in the top bucket by construction - the
            # thing being measured decides which bucket it lands in, and the
            # split stops meaning anything. (errors are projected - actual,
            # so projected = error + actual.)
            projections = [e + a for e, a in zip(errors, actuals)]
            paired = sorted(zip(projections, z), key=lambda t: t[0])

            # Split by the COEFFICIENT OF VARIATION (sd / projection), not just
            # by projection size. This is the split that matters for the top
            # buckets, and nothing was measuring it.
            #
            # A line at proj - 1.5sd is NEGATIVE whenever sd is near the mean,
            # so it gets skipped. The 90-100% bucket can therefore only ever
            # be filled by LOW-CV players. If the model understates the sd of
            # players who merely LOOKED consistent over ten games - which is
            # what regression to the mean predicts - that shows up here and
            # nowhere else.
            cvs = [(s / p if p > 0 else None) for p, s in
                   zip(projections, [sd_ for sd_ in sds])]
            with_cv = sorted(((c, v) for c, v in zip(cvs, z) if c is not None),
                             key=lambda t: t[0])
            cv_third = max(1, len(with_cv) // 3)
            by_cv = []
            for name, chunk in (("steady (low cv)", with_cv[:cv_third]),
                                ("mid", with_cv[cv_third:2 * cv_third]),
                                ("volatile (high cv)", with_cv[2 * cv_third:])):
                vals = [v for _, v in chunk]
                by_cv.append((name, len(vals),
                              statistics.pstdev(vals) if len(vals) > 1 else float("nan")))
            third = max(1, len(paired) // 3)
            by_size = []
            for name, chunk in (("low", paired[:third]),
                                ("mid", paired[third:2 * third]),
                                ("high", paired[2 * third:])):
                vals = [v for _, v in chunk]
                by_size.append(
                    (name, len(vals),
                     statistics.pstdev(vals) if len(vals) > 1 else float("nan"))
                )
            # The single most extreme z, because kurtosis is dominated by it.
            # One sample at z=9 contributes 9^4/n, which at n=470 is 14.0 -
            # i.e. the entire observed kurtosis of a market can be one game.
            # Reporting the max is what separates "this market has fat tails"
            # from "one row divided by a near-zero sd", and those call for
            # completely different responses.
            extreme = max(z, key=abs)

            # Each tail SEPARATELY. Kurtosis is symmetric, so it averages the
            # two together - and for RECEIVING_YARDS that hid the entire
            # problem: the right tail is modelled correctly while the left is
            # badly fat, and the pooled kurtosis came out looking THIN (6.06
            # against the Gamma's own 9.82). A symmetric statistic cannot
            # answer an asymmetric question.
            #
            # Compared against the Gamma the engine actually fits, not against
            # a normal. A Gamma at the shapes seen here has kurtosis near 10
            # and genuinely heavy tails by design; judging it by a normal's
            # threshold of 3 flags every healthy market.
            tails = {}
            for thresh in (1.0, 1.5, 2.0):
                below = sum(1 for v in z if v < -thresh) / len(z)
                above = sum(1 for v in z if v > thresh) / len(z)
                tails[thresh] = (below, above)

            # ERROR CONCENTRATION - is the MAE driven by a few blown-up games,
            # or is it spread evenly across ordinary ones?
            #
            # This is the question "the model is accurate except on outlier
            # games" actually asks, and neither MAE nor the tail table answers
            # it directly. MAE is an average, so it cannot say whether it is
            # made of many small errors or a few enormous ones; the tail table
            # counts extreme residuals but says nothing about how much of the
            # total error they own.
            #
            # Measured in real units (yards, receptions) rather than z,
            # because the claim is about real accuracy. The benchmark is a
            # plain normal, where by construction there is NO outlier problem:
            # its worst 5% own ~15% of total error, worst 10% ~26%, worst 25%
            # ~51%. A genuinely outlier-driven process (tight core, rare
            # blowups) runs closer to 32% / 42% / 63%.
            #
            # Near the normal's numbers means the errors are ordinarily
            # spread, and there is no outlier subpopulation to go and model -
            # the error is the irreducible week-to-week variance of the sport.
            # Well above them means there IS a distinct failure mode worth
            # hunting, and the games in it can be pulled out and inspected.
            # Lives in analysis/error_concentration.py, not inline here, so it
            # can be unit-tested without a database. See that module.
            #
            # `m3` - the market's OWN observed skew - selects the null, and
            # passing it is not optional. A right-skewed market concentrates
            # more than a normal with nothing wrong with it, so benchmarking
            # against a normal manufactures false positives: on real
            # RECEIVING_YARDS residuals the normal null reads +3.3 ("slightly
            # elevated") where the correctly-skewed null reads -1.4 ("on the
            # null"). Same data, opposite conclusion.
            concentration = error_concentration(errors, skew=m3)

            residuals = {"n": len(z), "mean": z_mean, "sd": z_sd,
                         "skew": m3, "kurtosis": m4, "by_size": by_size, "by_cv": by_cv,
                         "max_abs_z": extreme,
                         "kurt_from_max": (extreme ** 4) / len(z),
                         "concentration": concentration,
                         "tails": tails}

    total_n = sum(d["n"] for d in calibration.values())
    cal_error = (
        sum(abs(d["hits"] / d["n"] * 100 - (b * 10 + 5)) * d["n"]
            for b, d in calibration.items() if d["n"]) / total_n
    ) if total_n else None

    by_pos = defaultdict(list)
    for p_, _, a_, rid in collected:
        if rid in positions:
            by_pos[positions[rid]].append(p_ - a_)
    return {
        "bias_by_position": {k: (statistics.mean(v), statistics.mean(abs(x) for x in v), len(v))
                             for k, v in by_pos.items()},
        "noise_floor": noise_floor,
        "residuals": residuals,
        "cal_error": cal_error,
        "label": label,
        "n": len(errors),
        "dropped_low_projection": dropped,
        "abs_errors": abs_errors,
        # Keyed by sample so configs that filter different subsets can still
        # be compared fairly - MAE across different sample sets is not a
        # like-for-like number.
        "by_key": dict(zip(keys, abs_errors)),
        "mae": statistics.mean(abs_errors),
        "rmse": (statistics.mean(e * e for e in errors)) ** 0.5,
        "bias": statistics.mean(errors),
        "calibration": calibration,
        "mean_actual": statistics.mean(actuals),
        "mean_multiplier": statistics.mean(multipliers) if multipliers else None,
        "no_defense_data": no_data,
    }


def paired_bootstrap(a_by_key, b_by_key, iterations=2000, seed=7):
    """
    P(config b truly better than a) via paired resampling.

    Compares only samples BOTH configs produced a projection for. Configs with
    a longer lookback window keep players a shorter window filters out, so the
    raw sample sets differ; pairing on the intersection is what makes the
    comparison honest.
    """
    shared = sorted(set(a_by_key) & set(b_by_key))
    if len(shared) < 30:
        return None, len(shared)
    rng = random.Random(seed)
    diffs = [a_by_key[k] - b_by_key[k] for k in shared]  # positive => b better
    # Two configs that produce byte-identical projections give all-zero diffs.
    # The resampling loop then never sees a positive sample, reports P=0.00,
    # and the caller reads P<0.05 as "significantly worse" - which is how a
    # sweep of an inert parameter came back flagged significant nine times.
    if all(abs(d) < 1e-12 for d in diffs):
        return None, len(shared)
    n = len(diffs)
    wins = 0
    for _ in range(iterations):
        sample = sum(diffs[rng.randrange(n)] for _ in range(n)) / n
        if sample > 0:
            wins += 1
    return wins / iterations, len(shared)


def print_residuals(result):
    """
    Why the tails are wrong, when they are.

    z = (actual - projected) / sd. If the predictive distribution were right,
    z would have sd 1 and kurtosis ~3 (a Gamma's is a little above that, rising
    as it gets more skewed - roughly 3 + 6/k).

    Reading it:
      sd(z) ~ 1, kurtosis high    -> wrong SHAPE. Tails too thin for the
                                     family. sd inflation cannot fix this: it
                                     widens everything, overshooting the
                                     middle to reach the extremes.
      sd(z) climbs across sizes   -> HETEROGENEITY. Volatile players are
                                     under-modelled; each may be fine alone
                                     while the pooled tails come out fat.
      sd(z) > 1 uniformly         -> the sd estimate is simply too small, and
                                     more inflation IS the answer.
    """
    r = result.get("residuals")
    if not r:
        return
    print("\n  Standardised residuals  z = (actual - projected) / sd")
    print(f"    n={r['n']}   mean={r['mean']:+.3f}   sd={r['sd']:.3f}"
          f"   skew={r['skew']:+.2f}   kurtosis={r['kurtosis']:.2f}")
    sizes = "   ".join(f"{name} {sd:.2f} (n={n})" for name, n, sd in r["by_size"])
    print(f"    sd(z) by projection size:  {sizes}")
    if r.get("by_cv"):
        # The split that decides whether the top buckets are trustworthy:
        # only low-cv players can populate them at all.
        cvs = "   ".join(f"{name} {sd:.2f}" for name, n, sd in r["by_cv"])
        print(f"    sd(z) by sd/mean ratio:    {cvs}")
        vals = [sd for _, _, sd in r["by_cv"] if sd == sd]
        if len(vals) == 3 and vals[0] > vals[-1] * 1.25:
            print("      ^ steady players scatter MORE than their own sd implies - "
                  "consistency over ten games regresses, and the top probability "
                  "buckets are built entirely from these players.")
    if "max_abs_z" in r:
        share = r["kurt_from_max"] / r["kurtosis"] * 100 if r["kurtosis"] else 0
        print(f"    most extreme single z: {r['max_abs_z']:+.1f}"
              f"   contributing {r['kurt_from_max']:.1f} of the {r['kurtosis']:.1f} "
              f"kurtosis ({share:.0f}%)")
        if share > 50:
            print("    ::warning:: one sample drives most of the kurtosis - "
                  "check it isn't a near-zero projection before concluding "
                  "the tails are fat.")

    if r.get("concentration"):
        # The null is chosen from THIS market's skew, not fixed at a normal.
        # Named in the header because the same observed share means opposite
        # things against the two nulls, and a reader who assumes "normal"
        # would draw the wrong conclusion from a skewed market.
        null_skew = r["concentration"][0.05].get("null_skew", 0.0)
        null_name = (f"Gamma(skew {null_skew:.1f})" if null_skew >= 0.25
                     else "symmetric")
        print("    error concentration - who owns the MAE:")
        print(f"      {'worst':>10}{'share of error':>16}{null_name:>17}"
              f"{'excess':>9}{'MAE without them':>19}")
        for pct in sorted(r["concentration"]):
            c = r["concentration"][pct]
            excess = c["share"] - c["normal"]
            # One decimal, not zero. The whole finding on RECEIVING_YARDS is a
            # 1.4-point gap on the low side; rounded to integers it vanishes.
            print(f"      {pct * 100:>9.0f}%{c['share']:>15.1f}%"
                  f"{c['normal']:>16.1f}%{excess:>+9.1f}{c['mae_without']:>18.2f}")
        verdict = concentration_verdict(r["concentration"])
        if verdict:
            print(f"      ^ {verdict}")

    if r.get("tails"):
        print("    tail mass, each side separately (kurtosis cannot see this):")
        print(f"      {'beyond':>10}{'below -z':>11}{'above +z':>11}   asymmetry")
        for thresh, (below, above) in sorted(r["tails"].items()):
            ratio = (below / above) if above else float("inf")
            flag = "  <-- left tail much heavier" if ratio > 1.8 else ""
            print(f"      {thresh:>9.1f}z{below * 100:>10.1f}%{above * 100:>10.1f}%"
                  f"{ratio:>11.1f}x{flag}")

    notes = []
    if r["sd"] > 1.15:
        notes.append("sd(z) > 1: the sd estimate is too small overall")
    elif r["sd"] < 0.85:
        notes.append("sd(z) < 1: the sd estimate is too large overall")
    # Judged against the GAMMA the engine fits, not a normal. A Gamma at these
    # shapes has kurtosis near 10 by design, so a normal's threshold of 3 (or
    # the 5 this used) flags every healthy market and, worse, flagged a market
    # whose pooled tails were actually THINNER than the family it was using.
    implied = 3 + 6 / max((1.0 / max(r["sd"], 1e-6)) ** 2, 1e-6) if r["sd"] else None
    if r["kurtosis"] > 12:
        notes.append(f"kurtosis {r['kurtosis']:.1f}: heavy even for a Gamma "
                     f"- check the extreme z above before believing it")
    if r.get("tails"):
        below2, above2 = r["tails"].get(2.0, (0, 0))
        if above2 and below2 / above2 > 1.8:
            notes.append("the LEFT tail is much heavier than the right - a "
                         "symmetric widening (sd_inflation) cannot fix this")
    spread = [sd for _, _, sd in r["by_size"] if sd == sd]
    if len(spread) > 1 and max(spread) > 1.5 * min(spread):
        notes.append("sd(z) varies a lot by projection size: heterogeneity")
    for note in notes:
        print(f"    -> {note}")


def print_calibration(result):
    print("\n  Calibration — predicted P(over) vs observed")
    print("    bucket        n   predicted   observed    gap")
    for bucket in sorted(result["calibration"]):
        data = result["calibration"][bucket]
        if data["n"] < 25:
            continue
        observed = data["hits"] / data["n"] * 100
        predicted = bucket * 10 + 5
        print(f"     {bucket*10:>2}-{bucket*10+10:<4} {data['n']:>6}"
              f"      {predicted:>3}%     {observed:>6.1f}%   {observed-predicted:>+6.1f}")

    total_n = sum(d["n"] for d in result["calibration"].values())
    err = sum(abs(d["hits"] / d["n"] * 100 - (b * 10 + 5)) * d["n"]
              for b, d in result["calibration"].items() if d["n"]) / max(total_n, 1)
    print(f"    mean absolute calibration error: {err:.1f} points")


SWEEP = [
    ("baseline (old behaviour)", ProjectionConfig(
        half_life=0, k_opponent=0.01, k_location=0.01, w_opponent=0.25,
        w_location=0.20, use_minute_rates=False, recent_games=10, sd_inflation=1.0)),
    ("decay only", ProjectionConfig(
        half_life=5, k_opponent=0.01, k_location=0.01,
        w_opponent=0.25, w_location=0.20, use_minute_rates=False, sd_inflation=1.0)),
    ("decay + shrinkage", ProjectionConfig(sd_inflation=1.0)),
    ("+ minute rates", ProjectionConfig(use_minute_rates=True, sd_inflation=1.0)),
    ("fast decay", ProjectionConfig(half_life=3, sd_inflation=1.0)),
    ("slow decay", ProjectionConfig(half_life=9, sd_inflation=1.0)),
    ("no context adjustment", ProjectionConfig(w_opponent=0.0, w_location=0.0, sd_inflation=1.0)),
    ("longer window (25)", ProjectionConfig(recent_games=25, sd_inflation=1.0)),
    ("sd inflation 1.00", ProjectionConfig(sd_inflation=1.00)),
    ("sd inflation 1.10", ProjectionConfig(sd_inflation=1.10)),
    ("sd inflation 1.20 (default)", ProjectionConfig(sd_inflation=1.20)),
    ("sd inflation 1.35", ProjectionConfig(sd_inflation=1.35)),
    # The combination the previous sweep never tested: the longer window had
    # the best calibration of the accuracy configs, and sd inflation the best
    # overall. They may or may not compound.
    ("window 25 + sd 1.20", ProjectionConfig(recent_games=25, sd_inflation=1.20)),
    ("window 25 + sd 1.35", ProjectionConfig(recent_games=25, sd_inflation=1.35)),
]

# Player movement / role change, swept separately. Run with --only-moved: over
# the full population most players didn't move and didn't change role, so both
# adjustments are no-ops for them and any real effect is averaged away.
ROLE_SWEEP_NBA = [
    ("no role adjustment", ProjectionConfig(team_change_discount=1.0, usage_scale=None)),
    ("team discount only", ProjectionConfig(team_change_discount=0.40, usage_scale=None)),
    ("team discount 0.20", ProjectionConfig(team_change_discount=0.20, usage_scale=None)),
    ("exclude old team", ProjectionConfig(team_change_discount=0.01, usage_scale=None)),
    ("usage only (scale 0.60)", ProjectionConfig(team_change_discount=1.0, usage_scale=0.60)),
    ("usage only (scale 0.35)", ProjectionConfig(team_change_discount=1.0, usage_scale=0.35)),
    ("usage only (scale 1.00)", ProjectionConfig(team_change_discount=1.0, usage_scale=1.00)),
    ("both (default)", ProjectionConfig()),
    ("both, aggressive", ProjectionConfig(team_change_discount=0.20, usage_scale=0.35)),
]

# Opposing-defence strength. Unlike everything above it, this adds information
# the model has never seen - the opponent's recent form against the whole
# league - rather than reweighting the subject's own history. Run over the FULL
# population, not --only-moved: every game has an opponent.
DEFENSE_SWEEP_NBA = [
    ("no defence adjustment", ProjectionConfig(w_defense=0.0)),
    ("defence w=0.25", ProjectionConfig(w_defense=0.25)),
    ("defence w=0.50 (default)", ProjectionConfig(w_defense=0.50)),
    ("defence w=0.75", ProjectionConfig(w_defense=0.75)),
    ("defence w=1.00", ProjectionConfig(w_defense=1.00)),
    ("w=0.50, short window (6)", ProjectionConfig(w_defense=0.50, defense_games=6)),
    ("w=0.50, long window (20)", ProjectionConfig(w_defense=0.50, defense_games=20)),
    ("w=0.50, light shrink (k=2)", ProjectionConfig(w_defense=0.50, k_defense=2.0)),
    ("w=0.50, heavy shrink (k=8)", ProjectionConfig(w_defense=0.50, k_defense=8.0)),
    # Does the defence term make the stale "vs this franchise" term redundant?
    ("defence instead of vs-opponent",
     ProjectionConfig(w_defense=0.50, w_opponent=0.0)),
]

DEFENSE_SWEEP_NFL = [
    ("no defence adjustment", NFLProjectionConfig(w_defense=0.0)),
    ("defence w=0.25", NFLProjectionConfig(w_defense=0.25)),
    ("defence w=0.50 (default)", NFLProjectionConfig(w_defense=0.50)),
    ("defence w=0.75", NFLProjectionConfig(w_defense=0.75)),
    ("defence w=1.00", NFLProjectionConfig(w_defense=1.00)),
    ("w=0.50, short window (4)", NFLProjectionConfig(w_defense=0.50, defense_games=4)),
    ("w=0.50, long window (10)", NFLProjectionConfig(w_defense=0.50, defense_games=10)),
    ("w=0.50, light shrink (k=2)", NFLProjectionConfig(w_defense=0.50, k_defense=2.0)),
    ("w=0.50, heavy shrink (k=8)", NFLProjectionConfig(w_defense=0.50, k_defense=8.0)),
    # In the NFL the vs-opponent term is four meetings across up to five years.
    # If the defence term subsumes it, that's worth knowing.
    ("defence instead of vs-opponent",
     NFLProjectionConfig(w_defense=0.50, w_opponent=0.0)),
]


ROLE_SWEEP_NFL = [
    ("no role adjustment", NFLProjectionConfig(team_change_discount=1.0, usage_scale=None)),
    ("team discount only", NFLProjectionConfig(team_change_discount=0.40, usage_scale=None)),
    ("team discount 0.20", NFLProjectionConfig(team_change_discount=0.20, usage_scale=None)),
    ("exclude old team", NFLProjectionConfig(team_change_discount=0.01, usage_scale=None)),
    ("usage only (scale 0.60)", NFLProjectionConfig(team_change_discount=1.0, usage_scale=0.60)),
    ("usage only (scale 0.35)", NFLProjectionConfig(team_change_discount=1.0, usage_scale=0.35)),
    ("usage only (scale 1.00)", NFLProjectionConfig(team_change_discount=1.0, usage_scale=1.00)),
    ("both (default)", NFLProjectionConfig()),
    ("both, aggressive", NFLProjectionConfig(team_change_discount=0.20, usage_scale=0.35)),
]


NFL_SWEEP = [
    ("baseline (old behaviour)", NFLProjectionConfig(
        half_life=0, k_opponent=0.01, k_location=0.01,
        w_opponent=0.30, w_location=0.30, sd_inflation=1.0)),
    ("decay + shrinkage", NFLProjectionConfig(sd_inflation=1.0)),
    ("no context adjustment", NFLProjectionConfig(
        w_opponent=0.0, w_location=0.0, sd_inflation=1.0)),
    ("fast decay", NFLProjectionConfig(half_life=2.5, sd_inflation=1.0)),
    ("longer window (17)", NFLProjectionConfig(recent_games=17, sd_inflation=1.0)),
    # sd inflation swept from scratch - the NBA value must not be assumed to
    # carry over to a 17-game season with different variance structure.
    ("sd inflation 1.10", NFLProjectionConfig(sd_inflation=1.10)),
    ("sd inflation 1.20", NFLProjectionConfig(sd_inflation=1.20)),
    ("sd inflation 1.35", NFLProjectionConfig(sd_inflation=1.35)),
    ("sd inflation 1.50", NFLProjectionConfig(sd_inflation=1.50)),
]

# The game-environment layer, ISOLATED.
#
# Control is the live config, so "no environment" IS today's model and every
# row below changes exactly one thing. Same discipline as NFL_CV_SWEEP, and
# for the same reason: scored against the full NFL_SWEEP baseline the
# bootstrap would be answering a question about decay and weights too.
# Games cut short (injury, ejection, benching). Judge on --only-after-exit:
# over everyone the rule touches ~1 projection in 10 and is diluted.
NFL_EARLY_EXIT_SWEEP = [
    ("off (live)", NFLProjectionConfig()),
    ("<50% of median snaps, drop", NFLProjectionConfig(early_exit_ratio=0.5, early_exit_weight=0.0)),
    ("<50% of median snaps, x0.25", NFLProjectionConfig(early_exit_ratio=0.5, early_exit_weight=0.25)),
    ("<35% of median snaps, drop", NFLProjectionConfig(early_exit_ratio=0.35, early_exit_weight=0.0)),
    ("<65% of median snaps, x0.25", NFLProjectionConfig(early_exit_ratio=0.65, early_exit_weight=0.25)),
]

# Role-conditioned form (football/roles.py). Judge on --only-role-change:
# role changes are rare, so over everyone this is invisible by construction.
NFL_ROLE_WINDOW_SWEEP = [
    ("off (live)", NFLProjectionConfig()),
    ("role window, prior k=2", NFLProjectionConfig(role_window=True, role_prior_k=2.0)),
    ("role window, prior k=4", NFLProjectionConfig(role_window=True, role_prior_k=4.0)),
    ("role window, prior k=8", NFLProjectionConfig(role_window=True, role_prior_k=8.0)),
]

# Teammates out (football/redistribution.py). Judge on --only-teammate-out:
# a teammate is out for a small share of player-games.
NFL_REDISTRIBUTION_SWEEP = [
    ("off (live)", NFLProjectionConfig(track_teammates=True)),
    ("redistribute x0.5", NFLProjectionConfig(w_redistribution=0.5, track_teammates=True)),
    ("redistribute x1.0", NFLProjectionConfig(w_redistribution=1.0, track_teammates=True)),
    # v2 (item 27b): the pooled fit in core/absence_coeffs.json. Identical to
    # "off" until analysis/absence_fit.py --write has saved coefficients.
    ("learned x0.5", NFLProjectionConfig(w_redistribution=0.5, redistribution_mode="learned", track_teammates=True)),
    ("learned x1.0", NFLProjectionConfig(w_redistribution=1.0, redistribution_mode="learned", track_teammates=True)),
]

# NBA teammates out (item 27b: basketball/absence.py). Judge on
# --only-teammate-out. Absences come from the box score here (best case).
# The baseline tracks NEW absences only, so the slice (and the paired
# comparison) is "games where a rotation teammate just went out". "new" rows
# boost only those (coefficients "nba_fresh"); the all-absences row is the
# 3 Nov 2026 version, kept for comparison.
NBA_ABSENCE_SWEEP = [
    ("off (live)", ProjectionConfig(track_absence=True)),
    ("all absences x0.5", ProjectionConfig(w_absence=0.5, track_absence=True, absence_fresh_only=False)),
    ("new absences x0.5", ProjectionConfig(w_absence=0.5, track_absence=True)),
    ("new absences x1.0", ProjectionConfig(w_absence=1.0, track_absence=True)),
]

NFL_ENVIRONMENT_SWEEP = [
    ("live config (wind on)", NFLProjectionConfig()),
    # Implied team total, at increasing weight, on top of the live config.
    # Measured HARMFUL on --sample spread (see the config comment); kept so
    # a future variant (e.g. relative to the team's own usual total) has a
    # baseline to beat.
    ("implied total 0.25", NFLProjectionConfig(w_environment=0.25)),
    ("implied total 0.50", NFLProjectionConfig(w_environment=0.50)),
    ("implied total 0.75", NFLProjectionConfig(w_environment=0.75)),
    ("implied total 1.00", NFLProjectionConfig(w_environment=1.00)),
    # Wind switched back off - the pre-Sept-2026 model. Should come out WORSE
    # than the live config on --sample windy.
    ("without wind", NFLProjectionConfig(w_wind=0.0)),
]


# The cv-dependent sd correction, ISOLATED.
#
# Kept as its own list so `--cv-sweep` compares it against the current default
# and nothing else. Mixed into NFL_SWEEP it would be scored against a baseline
# that also differs in half_life, w_opponent and sd_inflation, and the paired
# bootstrap would be answering a different question than the one asked.
#
# The control is the live config, so "no correction" here IS today's model.
# Everything below changes exactly one thing relative to it.
NFL_CV_SWEEP = [
    ("no correction (current default)", NFLProjectionConfig()),
    # Level only - a flat multiplier on top of sd_inflation. This is the
    # "sd is simply too big" hypothesis: sd(z) was 0.805 overall.
    ("level 0.90", NFLProjectionConfig(cv_level=0.90)),
    ("level 0.80", NFLProjectionConfig(cv_level=0.80)),
    # Slope only - pull high-cv players' sd down harder than low-cv ones.
    # This is the "volatile players are the over-estimated ones" hypothesis:
    # sd(z) was 0.91 steady against 0.74 volatile.
    ("slope 0.25", NFLProjectionConfig(cv_slope=0.25)),
    ("slope 0.50", NFLProjectionConfig(cv_slope=0.50)),
    # Both, which is what the measured table actually asks for - every group
    # needs to come down, volatile further.
    ("level 0.90 + slope 0.25", NFLProjectionConfig(cv_level=0.90, cv_slope=0.25)),
    ("level 0.90 + slope 0.50", NFLProjectionConfig(cv_level=0.90, cv_slope=0.50)),
    ("level 0.80 + slope 0.25", NFLProjectionConfig(cv_level=0.80, cv_slope=0.25)),
    ("level 0.80 + slope 0.50", NFLProjectionConfig(cv_level=0.80, cv_slope=0.50)),
]

# Defence by position and role (item 3d, football/defense_vs_position.py).
# The control is today's team-level factor; "position" REPLACES it. Expect a
# smaller gain than the original team-level one (-0.20 MAE) - most of the
# signal was already captured. Read bias by position as well as the bootstrap.
from football.projection_engine import DVP_MIXED  # noqa: E402

NFL_DVP_SWEEP = [
    ("team-level (live)", NFLProjectionConfig()),
    ("no defence adjustment", NFLProjectionConfig(w_defense=0.0)),
    ("position", NFLProjectionConfig(defense_mode="position")),
    ("position, volume x0.5", NFLProjectionConfig(defense_mode="position", dvp_w_volume=0.5)),
    ("position, efficiency only", NFLProjectionConfig(defense_mode="position", dvp_w_volume=0.0)),
    ("position, k=8", NFLProjectionConfig(defense_mode="position", dvp_k=8.0)),
    ("position, w=1.0", NFLProjectionConfig(defense_mode="position", w_defense=1.0)),
    # The candidate live config from the first sweep (projection_engine.DVP_MIXED).
    ("mixed (candidate)", NFLProjectionConfig(defense_mode_by_stat=DVP_MIXED, dvp_k=8.0)),
]

LEAGUES = {
    "nba": dict(stats=VALID_STATS, sweep=SWEEP, role_sweep=ROLE_SWEEP_NBA,
                defense_sweep=DEFENSE_SWEEP_NBA, default=ProjectionConfig(),
                redistribution_sweep=NBA_ABSENCE_SWEEP,
                project=project_player_stat, default_stat="pts"),
    "nfl": dict(stats=NFL_VALID_PLAYER_STATS, sweep=NFL_SWEEP, role_sweep=ROLE_SWEEP_NFL,
                defense_sweep=DEFENSE_SWEEP_NFL, cv_sweep=NFL_CV_SWEEP,
                environment_sweep=NFL_ENVIRONMENT_SWEEP,
                early_exit_sweep=NFL_EARLY_EXIT_SWEEP,
                role_window_sweep=NFL_ROLE_WINDOW_SWEEP,
                redistribution_sweep=NFL_REDISTRIBUTION_SWEEP,
                dvp_sweep=NFL_DVP_SWEEP,
                default=NFLProjectionConfig(),
                project=project_nfl_player_stat, default_stat="RECEIVING_YARDS"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--league", choices=("nba", "nfl"), default="nba")
    parser.add_argument("--stat", action="append", default=None)
    parser.add_argument("--games", type=int, default=400)
    parser.add_argument("--sample", choices=("recent", "spread", "windy"), default="recent",
                        help="NFL only. recent = newest player-games (default; ~60 games at "
                             "--games 800). spread = seeded random sample across all seasons. "
                             "windy = outdoor games above 15 mph only.")
    parser.add_argument("--seed", type=int, default=0,
                        help="Seed for --sample spread/windy, so runs are repeatable.")
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--dvp-sweep", action="store_true", dest="dvp_sweep",
                        help="defence by position/role vs the team-level factor (NFL), with bias by position")
    parser.add_argument("--defense-sweep", action="store_true",
                        help="Sweep the opposing-defence adjustment. Run over the "
                             "full population - every game has an opponent.")
    parser.add_argument("--role-sweep", action="store_true",
                        help="Sweep the player-movement / role-change parameters.")
    parser.add_argument("--environment-sweep", action="store_true",
                        dest="environment_sweep",
                        help="Isolate the game-environment layer (implied team "
                             "total, wind) against the CURRENT default. Needs a "
                             "reseed first - the columns arrive empty.")
    parser.add_argument("--redistribution-sweep", action="store_true", dest="redistribution_sweep",
                        help="Teammates out: NFL v1 proportional + v2 learned; NBA minutes (item 27b). "
                             "Use with --only-teammate-out.")
    parser.add_argument("--only-teammate-out", action="store_true", dest="only_teammate_out",
                        help="Score only player-games where a teammate in his pool was Out/Doubtful.")
    parser.add_argument("--role-window-sweep", action="store_true", dest="role_window_sweep",
                        help="Role-conditioned form window (starter/backup games) with league-average shrinkage.")
    parser.add_argument("--only-role-change", action="store_true", dest="only_role_change",
                        help="Score only players whose current role differs from most of their window.")
    parser.add_argument("--early-exit-sweep", action="store_true", dest="early_exit_sweep",
                        help="Down-weight games the player left early (injury etc.).")
    parser.add_argument("--only-after-exit", action="store_true", dest="only_after_exit",
                        help="Score only projections whose window holds a game cut short "
                             "(decided from snaps at as_of, not hindsight).")
    parser.add_argument("--cv-sweep", action="store_true", dest="cv_sweep",
                        help="Isolate the cv-dependent sd correction against "
                             "the CURRENT default, changing nothing else. The "
                             "full --sweep compares against an old baseline "
                             "that also differs in decay and weights, which "
                             "answers a different question.")
    parser.add_argument("--empirical", action="store_true",
                        help="Price with the fitted residual curve from "
                             "data/residual_fits.json instead of the Gamma. "
                             "Run with and without to compare.")
    parser.add_argument("--min-projection", type=float, default=0.25,
                        dest="min_projection",
                        help="Drop samples whose projection is below this fraction "
                             "of the market median - below that the sd is a floor, "
                             "not a measurement. 0 disables.")
    parser.add_argument("--only-moved", action="store_true",
                        help="Restrict to players who changed team or workload. "
                             "Use with --role-sweep: over everyone else these "
                             "adjustments are no-ops and dilute the comparison.")
    args = parser.parse_args()

    league = LEAGUES[args.league]
    stats = args.stat or [league["default_stat"]]

    # Bring the schema up to the models before querying.
    #
    # The ORM selects every column the model declares, so a database missing
    # one fails the whole query with `column ... does not exist` - not the
    # column the run actually cares about, just the first one absent. A local
    # dev database that hasn't been reseeded since `targets` and the kicker
    # columns were added hits this immediately, and the error names a column
    # the backtest never asked for, which is thoroughly misleading.
    #
    # The API already runs these on every boot; this path connects straight to
    # Postgres and so never did. They're additive and idempotent
    # (ADD COLUMN IF NOT EXISTS), so running them here costs a few
    # milliseconds and removes a confusing failure. Note it adds the columns
    # EMPTY - a reseed is still what fills them.
    try:
        run_migrations(engine)
    except Exception as exc:
        print(f"  (schema check failed: {type(exc).__name__}: {exc})")
        print("  Continuing - the query below will say if a column is missing.")

    db = SessionLocal()
    try:
        if args.league == "nfl":
            raw = collect_nfl_samples(db, args.games, mode=args.sample, seed=args.seed)
            samples = [
                (s, g, opp) for s, g, opp in raw
                if nfl_prior_count(db, s.player_id, g.game_date) >= MIN_PRIOR_GAMES
            ]
        else:
            rows = collect_samples(db, args.games)
            samples = [
                (s, g, None) for s, g in rows
                if (g.away_team_id if s.is_home else g.home_team_id) is not None
                and prior_game_count(db, s.player_id, g.game_date) >= MIN_PRIOR_GAMES
            ]
        print(f"{args.league.upper()}: {len(samples)} usable samples")

        for stat_key in stats:
            # Market keys are uppercase; the column names they map to are not.
            # Typing the column name is the obvious mistake to make, so accept
            # either rather than printing a list and doing nothing.
            if stat_key not in league["stats"]:
                match = next(
                    (k for k in league["stats"] if k.lower() == stat_key.lower()),
                    None,
                )
                if match:
                    stat_key = match
                else:
                    print(f"Unknown stat '{stat_key}'. Options: {', '.join(league['stats'])}")
                    continue
            stat_col = league["stats"][stat_key]
            print(f"\n=== {stat_key.upper()} ===")

            if getattr(args, "dvp_sweep", False):
                configs = league.get("dvp_sweep")
                if not configs:
                    print("  (no defence-by-position sweep defined for this league)")
                    continue
            elif getattr(args, "redistribution_sweep", False):
                configs = league.get("redistribution_sweep")
                if not configs:
                    print("  (no redistribution sweep defined for this league)")
                    continue
            elif getattr(args, "role_window_sweep", False):
                configs = league.get("role_window_sweep")
                if not configs:
                    print("  (no role-window sweep defined for this league)")
                    continue
            elif getattr(args, "early_exit_sweep", False):
                configs = league.get("early_exit_sweep")
                if not configs:
                    print("  (no early-exit sweep defined for this league)")
                    continue
            elif args.environment_sweep:
                configs = league.get("environment_sweep")
                if not configs:
                    print("  (no environment sweep defined for this league)")
                    continue
            elif args.cv_sweep:
                configs = league.get("cv_sweep")
                if not configs:
                    print("  (no cv sweep defined for this league)")
                    continue
            elif args.defense_sweep:
                configs = league["defense_sweep"]
            elif args.role_sweep:
                configs = league["role_sweep"]
            elif args.sweep:
                configs = league["sweep"]
            else:
                configs = [("default", league["default"])]

            subset = is_role_affected if args.only_moved else None
            if args.only_after_exit:
                # Flag with a fixed rule so every config is scored on the SAME
                # games - the live config (off) reports no early exits.
                def subset(result, _flags=early_exit_flags):
                    snaps = [g.get("snaps") for g in result.get("recent_games") or []]
                    return any(_flags(snaps, 0.5))
            if args.only_teammate_out:
                def subset(result):
                    return bool(result.get("teammates_out"))
                print("  (restricted to player-games with a teammate out)")
            elif args.only_role_change:
                def subset(result):
                    return bool(result.get("role_changed"))
                print("  (restricted to players whose role changed - starter <-> backup)")
            elif args.only_after_exit:
                print("  (restricted to players with a game cut short in their window)")
            elif subset:
                print("  (restricted to players who changed team or workload)")

            results = []
            for label, cfg in configs:
                r = run(db, samples, stat_col, cfg, label,
                        project=league["project"], subset=subset, min_projection=args.min_projection,
                        market=stat_key if args.empirical else None,
                        split_positions=getattr(args, "dvp_sweep", False))
                if r:
                    results.append(r)
                    extra = ""
                    if r.get("mean_multiplier") is not None:
                        extra = f"  defx={r['mean_multiplier']:.3f}"
                        if r["no_defense_data"]:
                            extra += f" (!{r['no_defense_data']} no data)"
                    # Say how many low-projection samples were dropped. A
                    # silently cleaned number reads as one that never needed
                    # cleaning, and this filter changes the measured kurtosis
                    # by an order of magnitude on some markets.
                    cut = r.get("dropped_low_projection") or 0
                    print(f"  {label:<28} MAE={r['mae']:6.2f}  RMSE={r['rmse']:6.2f}"
                          f"  bias={r['bias']:+6.2f}  calErr={r['cal_error']:5.2f}"
                          f"  n={r['n']}{f' (-{cut} low)' if cut else ''}{extra}")

            if not results:
                continue

            if len(results) > 1:
                maes = {round(r["mae"], 4) for r in results}
                cal_errors = {round(r["cal_error"], 4) for r in results
                              if r.get("cal_error") is not None}
                if len(maes) == 1:
                    # Identical MAE is a RED FLAG for most sweeps and the
                    # EXPECTED result for some. The difference is whether the
                    # parameter touches the projection or only its spread.
                    #
                    # The defence sweep once returned byte-identical MAE for
                    # every value because the columns it read were NULL - that
                    # is what this warning is for. But a sweep over sd
                    # parameters cannot move MAE by construction: MAE is
                    # |projected - actual| and those parameters leave
                    # `projected` untouched. Firing here sent me looking for a
                    # NULL column that didn't exist.
                    #
                    # calErr moving proves the parameter IS reaching the model.
                    if len(cal_errors) > 1:
                        print("\n  (Identical MAE across configs is expected here - "
                              "these parameters change the SD, not the projection. "
                              "calErr varies, so they are reaching the model; judge "
                              "them on calibration.)")
                    else:
                        print("\n  ** Every config produced an IDENTICAL MAE *and* an "
                              "identical calErr. The parameter being swept is not "
                              "reaching the model at all - check for a column that is "
                              "NULL or a factor stuck at 1.0, rather than concluding "
                              "the adjustment doesn't help. **")

                base = results[0]
                print(f"\n  Paired bootstrap vs '{base['label']}' "
                      f"(P that the difference is real, not noise):")
                for r in results[1:]:
                    p, shared = paired_bootstrap(base["by_key"], r["by_key"])
                    if p is None:
                        note = ("identical to the baseline - the parameter had no effect"
                                if shared >= 30 else f"too few shared samples ({shared})")
                        print(f"    {r['label']:<28} {note}")
                        continue
                    # Recompute both MAEs on the shared subset only.
                    common = sorted(set(base["by_key"]) & set(r["by_key"]))
                    base_mae = statistics.mean(base["by_key"][k] for k in common)
                    r_mae = statistics.mean(r["by_key"][k] for k in common)
                    verdict = "significant" if (p > 0.95 or p < 0.05) else "noise"
                    print(f"    {r['label']:<28} dMAE={r_mae-base_mae:+.3f} (paired n={shared})"
                          f"  P={p:.2f}  [{verdict}]")

            if getattr(args, "dvp_sweep", False):
                groups = sorted({g for r in results for g in r.get("bias_by_position", {})})
                print("\n  Bias (projected - actual) by position / role, MAE in brackets:")
                print("    " + " " * 28 + "".join(f"{g:>16}" for g in groups))
                for r in results:
                    row = r.get("bias_by_position", {})
                    cells = "".join(
                        f"{row[g][0]:>+8.2f} ({row[g][1]:5.2f})" if g in row else f"{'-':>16}" for g in groups)
                    print(f"    {r['label']:<28}{cells}")
                print("    n: " + ", ".join(f"{g}={results[0]['bias_by_position'].get(g, (0, 0, 0))[2]}"
                                           for g in groups))

            # Only configs that ran on the SAME samples as the baseline can be
            # compared to the baseline's noise floor, or to each other, by raw
            # MAE. A config with a different filter (a longer window admits
            # players with more history, who are easier to predict) scores on
            # an easier set, and the difference is selection, not skill.
            #
            # Ignoring this produced a literally impossible line -
            #
            #   Noise floor: 12.22   Best achieved: 10.58  ->  -1.64 above
            #
            # beating an irreducible floor - while the paired bootstrap, which
            # intersects the sample sets properly, called the same config
            # noise at P=0.87. The machinery was right; this summary wasn't
            # using it.
            baseline_n = results[0]["n"]
            comparable = [r for r in results if r["n"] == baseline_n]
            odd_n = [r for r in results if r["n"] != baseline_n]

            floor = results[0]["noise_floor"]
            if floor:
                print(f"\n  Noise floor (perfect mean, irreducible game variance): MAE ~{floor:.2f}")
                best_mae = min(r["mae"] for r in comparable)
                print(f"  Best achieved: {best_mae:.2f}  "
                      f"-> {best_mae - floor:+.2f} above the floor"
                      f"   (over the baseline's {baseline_n} samples)")
                if best_mae < floor:
                    print("  ::warning:: below the floor, which is impossible - "
                          "the floor or the sd estimate is wrong.")

            best_cal = min(results, key=lambda r: r["cal_error"])
            print(f"  Best calibrated: {best_cal['label']} (calErr {best_cal['cal_error']:.2f})")

            best = min(comparable, key=lambda r: r["mae"])
            print(f"  Lowest MAE:      {best['label']} ({best['mae']:.2f}, "
                  f"{best['mae']/best['mean_actual']*100:.0f}% of mean {best['mean_actual']:.1f})")

            if odd_n:
                print("\n  Excluded from the two lines above - these ran on a "
                      "different sample set,\n  so their MAE is not comparable. "
                      "Read their paired dMAE instead:")
                for r in odd_n:
                    print(f"    {r['label']:<28} MAE={r['mae']:.2f}  n={r['n']} "
                          f"(baseline {baseline_n})")
            # Accuracy is at the noise floor, so calibration is the metric that
            # still moves - show that config's table.
            print_calibration(best_cal)
            print_residuals(best_cal)

            # Does the skew correction actually improve calibration?
            plain = run(db, samples, stat_col, league["default"], "normal",
                        skewed=False, project=league["project"], subset=subset, min_projection=args.min_projection,
                        market=stat_key if args.empirical else None)
            if plain:
                print("\n  --- same config with a SYMMETRIC normal (for comparison) ---")
                print_calibration(plain)
    finally:
        db.close()


if __name__ == "__main__":
    main()
