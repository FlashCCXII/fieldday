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

import math
import statistics
from statistics import NormalDist

from core import residual_model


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


def weighted_mean(values, weights):
    """Mean under caller-supplied weights, skipping None values."""
    pairs = [(v, w) for v, w in zip(values, weights) if v is not None and w is not None]
    if not pairs:
        return None
    total = sum(w for _, w in pairs)
    if total <= 0:
        return statistics.mean([v for v, _ in pairs])
    return sum(v * w for v, w in pairs) / total


def team_weights(same_team_flags, discount: float):
    """
    Down-weight games a player accumulated for a DIFFERENT team.

    A trade or a free-agent move changes scheme, target share and snap count,
    so old production describes a role the player no longer has. It doesn't
    become meaningless though - it still carries talent - which is why this
    discounts rather than excludes. Excluding would leave a player traded two
    weeks ago with a two-game sample, which is noisier than a longer history at
    reduced weight.

    `same_team_flags` is most-recent-first, aligned with the values. A None flag
    (team unknown for that row) is treated as "same", so rows seeded before
    per-game team tracking existed are not silently penalised.
    """
    return [1.0 if flag is not False else discount for flag in same_team_flags]


def usage_weights(usages, reference, scale: float, floor: float = 0.25):
    """
    Weight each game by how closely its usage matched the player's CURRENT
    usage level.

    This is the depth-chart signal, measured rather than declared. A published
    depth chart says "RB2"; snap counts say he played 31% of downs in October
    and 74% since the starter went down. The second is what actually drives a
    projection, and it needs no separate feed.

    The effect is a soft version of "last N games at the current role": games at
    a similar workload keep full weight, games at a very different workload fade
    toward `floor`. A promoted backup stops being projected off his backup
    snaps; a demoted starter stops being projected off his starter snaps.

    `usages` is most-recent-first. Rows with no usage recorded get weight 1.0 -
    snap coverage is ~82% after the gsis crosswalk, so missing data must not be
    read as "usage was zero", which would erase the player's best games.
    """
    if reference is None or reference <= 0 or scale is None or scale <= 0:
        return [1.0] * len(usages)

    weights = []
    for u in usages:
        if u is None or u <= 0:
            weights.append(1.0)
            continue
        # Relative gap, so this behaves the same for a 70-snap RB and a
        # 30-minute guard without per-sport tuning.
        gap = abs(u - reference) / reference
        weights.append(max(floor, math.exp(-gap / scale)))
    return weights


def defense_factor(allowed_values, league_average, k: float = 4.0, weight: float = 1.0,
                   half_life: float = None, clip=(0.70, 1.35)):
    """
    How much to scale a projection for the quality of the defence being faced.

    Returns a MULTIPLIER. A defence conceding exactly league average returns
    1.0 and changes nothing. One conceding 30% less pulls the projection down.

    This is the first adjustment in the model that adds information from
    outside the subject's own history. Everything before it - recency decay,
    shrinkage, the role weighting - reweights the same games. The
    "vs opponent" term looks like a defensive adjustment but isn't: it uses the
    player's personal history against that franchise, which in the NFL can be
    four meetings spread over five years and a different coaching staff.

    Shrunk by sample size for the same reason as shrunk_delta - three games is
    not enough to declare a defence elite - and clipped, because an extreme
    ratio early in a season is almost always schedule noise rather than a
    defence that will really hold a back to a third of his average.

    On `allowed_values` being per-GAME totals rather than per-play rates: yes,
    that is partly game script. A defence looks good against the run when its
    offence goes two scores up and opponents stop running. But the aim here is
    to PREDICT the next game, not to measure defensive talent in isolation -
    and the causes of that game script (a good offence, a fast pace) persist
    week to week, so they belong in the forecast rather than being normalised
    out of it.
    """
    values = [v for v in allowed_values if v is not None]
    if not values or not league_average or league_average <= 0 or not weight:
        return 1.0

    allowed = decayed_mean(values, half_life)
    if allowed is None:
        return 1.0

    raw_ratio = allowed / league_average
    n = len(values)
    shrunk = 1.0 + (raw_ratio - 1.0) * (n / (n + k)) * weight
    return max(clip[0], min(clip[1], shrunk))


def early_exit_flags(usages, ratio):
    """
    Which games were cut short - the player left early (injury, ejection,
    benching) and his line reflects a fraction of a game, not a bad game.

    A game counts as cut short when his snaps fall below `ratio` x his MEDIAN
    snaps over the window. Median, not mean or "last 3", so the short game
    can't drag its own reference down. Rows with no snap count are never
    flagged (coverage is ~82%; missing is not zero). `ratio` None -> no flags.

    Different from usage_weights: that fades games at a different ROLE (a
    backup's 20-snap games once he starts). This catches one-off partial games
    for a player whose role hasn't changed - Kyler Murray's 18-yard game when
    he got hurt in the first quarter (Sept 2026).
    """
    if ratio is None or ratio <= 0:
        return [False] * len(usages)
    known = sorted(u for u in usages if u is not None and u > 0)
    if len(known) < 3:
        return [False] * len(usages)
    mid = len(known) // 2
    median = known[mid] if len(known) % 2 else (known[mid - 1] + known[mid]) / 2
    return [u is not None and u > 0 and u < ratio * median for u in usages]


def combine_weights(*weight_lists):
    """Element-wise product of several weight vectors."""
    lists = [w for w in weight_lists if w]
    if not lists:
        return []
    return [math.prod(ws) for ws in zip(*lists)]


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

    KNOWN GAP - the next model change, deliberately not made yet
    -----------------------------------------------------------
    This takes ten games of observed spread at face value. It shouldn't. A
    player who merely LOOKED consistent over ten games regresses, and the
    backtest measures exactly that (RECEIVING_YARDS, n=541, walk-forward):

        sd(z) by sd/mean ratio:  steady 0.91   mid 0.74   volatile 0.74

    z = (actual - projected)/sd, so sd(z) = 1 means the sd was right. Steady
    players scatter ~23% more relative to their own sd than volatile ones -
    their sd is understated, everyone else's is overstated.

    It matters more than that spread suggests, because of a selection effect.
    A probe line at proj - 1.5*sd is NEGATIVE when sd is near the mean, so it
    gets skipped; the 80-100% probability buckets can therefore ONLY be filled
    by low-cv players. Those buckets read:

        80-90    stated 85%   ->  hit 75.8%   (-9.2)
        90-100   stated 95%   ->  hit 83.8%  (-11.2)

    That is not "the model is overconfident at the top". It is one
    subpopulation's sd being wrong, seen through a filter that shows only
    them. Six other explanations were tested and rejected first - busts,
    compound catches x yards-per-catch, an undersized sd overall, player
    heterogeneity by projection size, fat tails, and an asymmetric left tail
    (receiving yards is floored at zero, so it has no left tail at all).

    The fix is shrinkage toward the market's mean cv, weighted by how few
    games the estimate rests on - the same n/(n+k) form used for the context
    deltas. It changes every projection in the app, so it needs its own sweep
    to fit k rather than a guessed constant.

    Until then, treat stated probabilities above ~80% as unreliable. Below
    that, every market measures within ~3 points.
    """
    values = [v for v in values if v is not None]
    if len(values) > 1:
        sd = statistics.stdev(values)
    else:
        sd = 0.0
    if fallback_mean is not None and fallback_mean > 0:
        sd = max(sd, fallback_mean ** 0.5)
    return sd


def over_probability(mean: float, sd: float, line: float, skewed: bool = True,
                     market: str = None) -> float:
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

    `market` opts into the MEASURED residual distribution for that market,
    when one has been fitted (see core/residual_model.py). This exists because
    the Gamma turned out to be right in mean, variance and skew but too thin
    in the tails for RECEIVING_YARDS - kurtosis 14.2 against the 9.8 its own
    shape implies - which showed up as an 85% bucket hitting 73%. Markets
    without a fit keep the Gamma, so this is additive.
    """
    if mean is None:
        return 0.5
    sd = max(sd, 1e-6)

    # Measured first, when available: it is derived from how this market
    # actually behaved, not from a family chosen on its behalf.
    if skewed and market:
        fit = residual_model.fit_for(market)
        if fit is not None:
            p = fit.p_above((line - mean) / sd)
            # The empirical curve returns exactly 0 or 1 past its measured
            # range. Those are honest statements about what 470 games can
            # show, but a quoted probability of 0% or 100% is not - clamp to
            # the resolution the sample actually supports.
            edge = 1.0 / (2 * fit.n)
            return min(max(p, edge), 1 - edge)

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


def hit_probability(mean: float, sd: float, line: float, direction: str,
                    skewed: bool = True, market: str = None) -> float:
    p_over = over_probability(mean, sd, line, skewed=skewed, market=market)
    return p_over if direction == "OVER" else 1 - p_over


def describe_likelihood(percentage: int) -> str:
    # Plain words (item 25). Never "guarantee": an 80% pick misses 1 in 5.
    if percentage >= 80:
        return "Very likely"
    if percentage >= 60:
        return "Likely"
    if percentage >= 40:
        return "Toss-up"
    return "Unlikely"


def as_likelihood(probability: float):
    percentage = round(max(1, min(99, probability * 100)))
    return {"percentage": percentage, "text": describe_likelihood(percentage)}


# --- Fair line and probability ladder ---------------------------------------
#
# The frontend used to headline the MEAN and pre-fill the line with it. For a
# right-skewed stat the median sits below the mean, so a receiver projected
# for 62 yards is more likely than not to finish UNDER 62 - the app showed
# "projects 62" next to "63% under" at the same number, which reads as a bug.
#
# The fair line is the half-point line closest to a coin flip: the number a
# book would hang if it agreed with us. It's what gets headlined now, with the
# mean second.
#
# The ladder is P(over) at every half-point line across the plausible range,
# computed HERE with the same function that prices a single line, so the
# client's line stepper is a lookup and never a second implementation of the
# probability maths. (Two implementations disagreeing is exactly how the old
# "model leans here" bug happened.)

LADDER_STEP = 1.0          # between .5 lines: 60.5, 61.5, 62.5 ...
LADDER_TAIL = 0.03         # stop once P(over) is within 3% of 0 or 1
LADDER_MAX_POINTS = 241    # passing yards (sd ~70) needs ~230 at step 1


def _half_point(x: float, min_line=0.5) -> float:
    """The .5 line at or just below x (never below `min_line`, if one is set)."""
    line = math.floor(x) + 0.5
    if line > x:
        line -= 1.0
    return line if min_line is None else max(min_line, line)


def probability_ladder(mean: float, sd: float, skewed: bool = True,
                       market: str = None, min_line=0.5):
    """
    {"fair_line", "fair_p_over", "start", "step", "over_pct", "under_pct"},
    or None when there's nothing to price (no mean, or a zero/negative
    projection).

    over_pct[i] / under_pct[i] are the displayed percentages for the line
    start + i*step, produced by as_likelihood - the same function that prices
    a single line - so a rung and a request for that exact line can never
    differ, not even by a rounding rule (Python rounds half to even,
    JavaScript half up; shipping finished integers sidesteps that). Lines are
    all .5, so there are no pushes on integer stats.
    """
    if mean is None or sd is None:
        return None
    # Counting stats can't be negative, so a zero projection has nothing to
    # price. A spread (margin) can: pass min_line=None and negatives are fine.
    if min_line is not None and mean <= 0:
        return None

    def p(line):
        return over_probability(mean, sd, line, skewed=skewed, market=market)

    centre = _half_point(mean, min_line)
    lo = centre
    while (min_line is None or lo > min_line) and p(lo) < 1 - LADDER_TAIL and (centre - lo) / LADDER_STEP < LADDER_MAX_POINTS // 2:
        lo -= LADDER_STEP
    hi = centre
    while p(hi) > LADDER_TAIL and (hi - centre) / LADDER_STEP < LADDER_MAX_POINTS // 2:
        hi += LADDER_STEP

    n = int(round((hi - lo) / LADDER_STEP)) + 1
    lines = [lo + i * LADDER_STEP for i in range(n)]
    probs = [p(line) for line in lines]

    # Closest to 50/50. On a tie (exactly symmetric around two lines) take the
    # lower line, i.e. the one where over is the (slight) favourite.
    best = min(range(n), key=lambda i: (abs(probs[i] - 0.5), lines[i]))
    return {
        "fair_line": lines[best],
        "fair_p_over": round(probs[best], 3),
        "start": lines[0],
        "step": LADDER_STEP,
        "over_pct": [as_likelihood(x)["percentage"] for x in probs],
        "under_pct": [as_likelihood(1 - x)["percentage"] for x in probs],
    }
