# backend/core/projection_math.py
#
# Shared statistical helpers for the projection engines.
#
# Three ideas live here, replacing the previous "weighted average of levels":
#
#   1. Recency decay - a flat mean over the last 10 games treats last night
#      and three weeks ago identically. Exponential weights track form.
#
#   2. Deltas, not levels - the old formula blended recent_avg with home_avg
#      and vs_opponent_avg as separate *levels*, but recent_avg already
#      contains those games, so they were double-counted. Here a baseline is
#      adjusted by how much a context differs from it.
#
#   3. Shrinkage - a "last 4 vs opponent" sample carried 25-30% weight even
#      when it was a single game. Adjustments are scaled by n/(n+k) so small
#      samples move the projection proportionally less.

import statistics
from statistics import NormalDist


def decayed_weights(count: int, half_life: float):
    """Weights for a most-recent-first sequence. A game `half_life` games
    back counts half as much as the most recent one."""
    if half_life is None or half_life <= 0:
        return [1.0] * count
    return [0.5 ** (i / half_life) for i in range(count)]


def decayed_mean(values, half_life: float = None):
    """Recency-weighted mean. `values` must be ordered most recent first."""
    values = [v for v in values if v is not None]
    if not values:
        return None
    weights = decayed_weights(len(values), half_life)
    total = sum(weights)
    if total == 0:
        return statistics.mean(values)
    return sum(v * w for v, w in zip(values, weights)) / total


def robust_decayed_mean(values, half_life: float = None, trim_low: int = 1, min_n: int = 6):
    """
    Recency-weighted mean with the lowest observations dropped.

    Used for projecting minutes. Plain `rate x mean(minutes)` is almost
    identical to `mean(totals)` when rate and minutes are uncorrelated, so
    per-minute modelling only pays off if the minutes estimate is more robust
    than a raw average. Low-minute games are nearly always anomalies - foul
    trouble, an early injury exit, garbage time in a blowout - and they drag
    the average toward outcomes that say nothing about the player's usual role.
    """
    values = [v for v in values if v is not None]
    if len(values) < min_n or trim_low <= 0:
        return decayed_mean(values, half_life)

    # Drop the lowest `trim_low` values while preserving recency order.
    drop_indices = set(sorted(range(len(values)), key=lambda i: values[i])[:trim_low])
    kept = [v for i, v in enumerate(values) if i not in drop_indices]
    return decayed_mean(kept, half_life)


def shrunk_delta(sample_values, baseline, k: float, half_life: float = None):
    """
    How far a context (vs-opponent, home, away) sits from the baseline, scaled
    down when the sample is small.

    With k=6: one game contributes 1/7 of its raw signal, four games 4/10,
    ten games 10/16. Returns 0.0 for an empty sample, which leaves the
    baseline untouched - never deflates it the way a 0.0 *level* did.
    """
    sample_values = [v for v in sample_values if v is not None]
    if not sample_values or baseline is None:
        return 0.0
    sample_mean = decayed_mean(sample_values, half_life)
    if sample_mean is None:
        return 0.0
    n = len(sample_values)
    return (sample_mean - baseline) * (n / (n + k))


def dispersion(values, fallback_mean=None):
    """Standard deviation, with a Poisson-ish floor for small counting stats.

    A player who scored 2, 2, 2, 2 threes has an observed sd of 0, which would
    imply certainty. For count data the variance is at least ~the mean.
    """
    values = [v for v in values if v is not None]
    if len(values) > 1:
        sd = statistics.stdev(values)
    else:
        sd = 0.0
    if fallback_mean is not None and fallback_mean > 0:
        sd = max(sd, fallback_mean ** 0.5)
    return sd


def over_probability(mean: float, sd: float, line: float, skewed: bool = True) -> float:
    """
    P(X > line).

    Counting stats (points, rebounds, yards) are right-skewed and non-negative:
    a player can have a huge game far above his average, but can't go below
    zero. A symmetric normal centred on the mean therefore overstates P(over)
    near the line - backtesting showed a stated 55% hitting only ~42%.

    With `skewed=True` a Gamma with the same mean and variance is used
    instead, evaluated via the Wilson-Hilferty cube-root normal approximation
    so this stays dependency-free. Gamma has median < mean, which is the
    correct shape for this data.
    """
    if mean is None:
        return 0.5
    sd = max(sd, 1e-6)

    if not skewed or mean <= 0:
        return 1 - NormalDist(mean, sd).cdf(line)

    if line <= 0:
        return 1.0

    # Gamma moment-matched to (mean, sd): shape k, scale theta.
    k = (mean / sd) ** 2
    theta = (sd ** 2) / mean
    if k <= 0 or theta <= 0:
        return 1 - NormalDist(mean, sd).cdf(line)

    # Wilson-Hilferty: (X / (k*theta))^(1/3) ~ Normal(1 - 1/(9k), sqrt(1/(9k)))
    z_mean = 1 - 1 / (9 * k)
    z_sd = (1 / (9 * k)) ** 0.5
    z = ((line / (k * theta)) ** (1 / 3) - z_mean) / z_sd
    return 1 - NormalDist(0, 1).cdf(z)


def hit_probability(mean: float, sd: float, line: float, direction: str, skewed: bool = True) -> float:
    p_over = over_probability(mean, sd, line, skewed=skewed)
    return p_over if direction == "OVER" else 1 - p_over


def describe_likelihood(percentage: int) -> str:
    if percentage >= 80:
        return "Near Guarantee"
    if percentage >= 60:
        return "Likely"
    if percentage >= 40:
        return "Possible"
    return "Unlikely"


def as_likelihood(probability: float):
    percentage = round(max(1, min(99, probability * 100)))
    return {"percentage": percentage, "text": describe_likelihood(percentage)}
