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
import os
import random
import statistics
import sys
from collections import defaultdict

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import desc
from dotenv import load_dotenv

load_dotenv()

from database.db_updater import SessionLocal  # noqa: E402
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
from core.projection_math import over_probability  # noqa: E402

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


def collect_nfl_samples(db, limit):
    """
    NFL player-games, newest first, paired with the opponent they faced.

    Home/away and opponent must be derived from the player's CURRENT team
    abbreviation - NFLPlayerGameStats has no per-game team column. Games where
    neither side matches (the player was elsewhere that season) are skipped
    rather than guessed at.
    """
    rows = (
        db.query(NFLPlayerGameStats, NFLGame, NFLPlayer.team_abbr)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .join(NFLPlayer, NFLPlayerGameStats.player_id == NFLPlayer.id)
        .order_by(desc(NFLGame.game_date))
        .limit(limit * 3)
        .all()
    )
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


def run(db, samples, stat_col, config, label, skewed=True, project=None, subset=None):
    """
    `subset` optionally filters on the PROJECTION RESULT, not the sample, so a
    slice like "only players who changed role" is decided by what the engine
    actually saw at `as_of` rather than by hindsight.
    """
    errors, actuals, sds, keys = [], [], [], []
    # An adjustment that silently does nothing looks exactly like an adjustment
    # that doesn't help. Tracking what it actually applied is what separates
    # them - the first NFL defence sweep returned identical numbers for every
    # parameter because the columns it read were NULL, and nothing said so.
    multipliers, no_data = [], 0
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

        errors.append(projected - actual)
        actuals.append(actual)
        sds.append(sd)
        keys.append(stat_row.id)

        for offset in LINE_OFFSETS:
            line = round((projected + offset * sd) * 2) / 2
            if line <= 0:
                continue
            p_over = over_probability(projected, sd, line, skewed=skewed)
            bucket = min(9, max(0, int(p_over * 10)))
            calibration[bucket]["n"] += 1
            calibration[bucket]["hits"] += 1 if actual > line else 0

    if not errors:
        print(f"  {label}: no usable samples")
        return None

    abs_errors = [abs(e) for e in errors]

    # Expected MAE if the projection were the TRUE mean and outcomes were
    # drawn from the player's own dispersion: E|X-mu| ~ 0.8 * sigma. This is
    # the floor no amount of reweighting can beat using box-score data alone.
    # Divide out sd_inflation: it widens the predictive distribution for
    # calibration purposes but says nothing about the true game-to-game
    # variance. Leaving it in inflated the floor by the same factor, which is
    # how a config ended up scoring BELOW its own supposed floor.
    inflation = getattr(config, "sd_inflation", 1.0) or 1.0
    noise_floor = (statistics.mean(sds) / inflation) * 0.7979 if sds else None

    total_n = sum(d["n"] for d in calibration.values())
    cal_error = (
        sum(abs(d["hits"] / d["n"] * 100 - (b * 10 + 5)) * d["n"]
            for b, d in calibration.items() if d["n"]) / total_n
    ) if total_n else None

    return {
        "noise_floor": noise_floor,
        "cal_error": cal_error,
        "label": label,
        "n": len(errors),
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

LEAGUES = {
    "nba": dict(stats=VALID_STATS, sweep=SWEEP, role_sweep=ROLE_SWEEP_NBA,
                defense_sweep=DEFENSE_SWEEP_NBA, default=ProjectionConfig(),
                project=project_player_stat, default_stat="pts"),
    "nfl": dict(stats=NFL_VALID_PLAYER_STATS, sweep=NFL_SWEEP, role_sweep=ROLE_SWEEP_NFL,
                defense_sweep=DEFENSE_SWEEP_NFL, default=NFLProjectionConfig(),
                project=project_nfl_player_stat, default_stat="RECEIVING_YARDS"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--league", choices=("nba", "nfl"), default="nba")
    parser.add_argument("--stat", action="append", default=None)
    parser.add_argument("--games", type=int, default=400)
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--defense-sweep", action="store_true",
                        help="Sweep the opposing-defence adjustment. Run over the "
                             "full population - every game has an opponent.")
    parser.add_argument("--role-sweep", action="store_true",
                        help="Sweep the player-movement / role-change parameters.")
    parser.add_argument("--only-moved", action="store_true",
                        help="Restrict to players who changed team or workload. "
                             "Use with --role-sweep: over everyone else these "
                             "adjustments are no-ops and dilute the comparison.")
    args = parser.parse_args()

    league = LEAGUES[args.league]
    stats = args.stat or [league["default_stat"]]
    db = SessionLocal()
    try:
        if args.league == "nfl":
            raw = collect_nfl_samples(db, args.games)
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
            if stat_key not in league["stats"]:
                print(f"Unknown stat '{stat_key}'. Options: {', '.join(league['stats'])}")
                continue
            stat_col = league["stats"][stat_key]
            print(f"\n=== {stat_key.upper()} ===")

            if args.defense_sweep:
                configs = league["defense_sweep"]
            elif args.role_sweep:
                configs = league["role_sweep"]
            elif args.sweep:
                configs = league["sweep"]
            else:
                configs = [("default", league["default"])]

            subset = is_role_affected if args.only_moved else None
            if subset:
                print("  (restricted to players who changed team or workload)")

            results = []
            for label, cfg in configs:
                r = run(db, samples, stat_col, cfg, label,
                        project=league["project"], subset=subset)
                if r:
                    results.append(r)
                    extra = ""
                    if r.get("mean_multiplier") is not None:
                        extra = f"  defx={r['mean_multiplier']:.3f}"
                        if r["no_defense_data"]:
                            extra += f" (!{r['no_defense_data']} no data)"
                    print(f"  {label:<28} MAE={r['mae']:6.2f}  RMSE={r['rmse']:6.2f}"
                          f"  bias={r['bias']:+6.2f}  calErr={r['cal_error']:5.2f}"
                          f"  n={r['n']}{extra}")

            if not results:
                continue

            if len(results) > 1:
                maes = {round(r["mae"], 4) for r in results}
                if len(maes) == 1:
                    print("\n  ** Every config produced an IDENTICAL MAE. The parameter "
                          "being swept is not reaching the projection at all - check "
                          "for a column that is NULL or a factor stuck at 1.0, rather "
                          "than concluding the adjustment doesn't help. **")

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

            floor = results[0]["noise_floor"]
            if floor:
                print(f"\n  Noise floor (perfect mean, irreducible game variance): MAE ~{floor:.2f}")
                print(f"  Best achieved: {min(r['mae'] for r in results):.2f}  "
                      f"-> {min(r['mae'] for r in results) - floor:+.2f} above the floor")

            best_cal = min(results, key=lambda r: r["cal_error"])
            print(f"  Best calibrated: {best_cal['label']} (calErr {best_cal['cal_error']:.2f})")

            best = min(results, key=lambda r: r["mae"])
            print(f"  Lowest MAE:      {best['label']} ({best['mae']:.2f}, "
                  f"{best['mae']/best['mean_actual']*100:.0f}% of mean {best['mean_actual']:.1f})")
            # Accuracy is at the noise floor, so calibration is the metric that
            # still moves - show that config's table.
            print_calibration(best_cal)

            # Does the skew correction actually improve calibration?
            plain = run(db, samples, stat_col, league["default"], "normal",
                        skewed=False, project=league["project"], subset=subset)
            if plain:
                print("\n  --- same config with a SYMMETRIC normal (for comparison) ---")
                print_calibration(plain)
    finally:
        db.close()


if __name__ == "__main__":
    main()
