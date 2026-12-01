# Core logic for calculating NFL player projections
#
# Mirrors the structure of basketball/projection_engine.py: recency-weighted
# baseline, context applied as shrunk deltas rather than blended levels, and
# probabilities from a skewed distribution instead of a raw hit count.
#
# The constants are NOT copied from the NBA engine. NFL has ~17 games a season
# instead of 82, different variance, and most opponents recur only every few
# years, so sd_inflation and the shrinkage terms have to be fitted separately -
# see analysis/backtest.py --league nfl.

import math
import statistics
from dataclasses import dataclass, replace
from typing import Optional

from sqlalchemy.orm import Session, contains_eager
from sqlalchemy import desc, or_

from football.models import (
    NFLGame,
    NFLInjury,
    NFLPlayer,
    NFLPlayerGameStats,
    NFLTeam,
)
from football.schemas import NFLPlayerProjectionResponse, NFLPlayerAnalysis
from core.projection_math import (
    as_likelihood,
    probability_ladder,
    combine_weights,
    decayed_mean,
    early_exit_flags,
    decayed_weights,
    defense_factor,
    dispersion,
    hit_probability,
    shrunk_delta,
    team_weights,
    usage_weights,
    weighted_mean,
)
from datetime import timedelta

from core import availability, clock, defense, environment
from core.request_cache import session_memo
from core import consistency
from football import redistribution, roles
from core.breakdown import Waterfall

# --- Player Valid Stats ---
NFL_VALID_PLAYER_STATS = {
    "PASSING_YARDS": "passing_yards",
    "PASSING_TDS": "passing_tds",
    "INTERCEPTIONS": "interceptions",
    "PASS_ATTEMPTS": "pass_attempts",
    "PASS_COMPLETIONS": "pass_completions",
    "LONGEST_PASS": "longest_pass",
    "RUSHING_YARDS": "rushing_yards",
    "RUSHING_TDS": "rushing_tds",
    "RUSHING_ATTEMPTS": "rushing_attempts",
    "LONGEST_RUSH": "longest_rush",
    "TARGETS": "targets",
    "RECEPTIONS": "receptions",
    "RECEIVING_YARDS": "receiving_yards",
    "RECEIVING_TDS": "receiving_tds",
    "LONGEST_RECEPTION": "longest_reception",
    "FUMBLES_LOST": "fumbles_lost",
    "FIELD_GOALS_MADE": "field_goals_made",
    "FIELD_GOALS_ATTEMPTED": "field_goals_attempted",
    "EXTRA_POINTS_MADE": "extra_points_made",
}

# Markets that are a RATIO of two of the columns above rather than a column of
# their own. Kept separate because they cannot go through the normal path:
# every projection here works by averaging a per-game value, and averaging a
# per-game ratio is the wrong operation. See project_nfl_rate_stat.
NFL_RATE_STATS = {
    # (numerator, denominator, scale, kind). "proportion" is bounded by scale
    # and gets a binomial sd; "ratio" is unbounded (yards per carry) and uses
    # the player's observed spread.
    # completions / attempts, as a percentage
    "COMPLETION_PCT": ("pass_completions", "pass_attempts", 100.0, "proportion"),
    # Yards per carry: TOTAL yards / TOTAL carries across the window
    # (carry-weighted), never an average of per-game YPC - 3 carries for 40
    # yards is a fluke, not a 13.3 YPC back.
    "YARDS_PER_CARRY": ("rushing_yards", "rushing_attempts", 1.0, "ratio"),
}


def is_rate_stat(prop_type: str) -> bool:
    return (prop_type or "").upper() in NFL_RATE_STATS


# Markets that are a weighted SUM of existing columns.
#
# Projected per-column and added, rather than summed per-game and then
# projected. Those give different answers, and the first is right: each
# component gets its own recency decay, role weighting and opponent
# adjustment, which is the whole point of the engine. Summing first would
# throw that away and treat "rush + rec yards" as one undifferentiated stat
# that no defence adjustment could speak to.
#
# The variance is NOT the sum of the variances. A back who gets more carries
# in a game-script blowout also gets fewer targets, so the components are
# correlated and adding sds independently would overstate the spread. See
# project_nfl_composite_stat for how that's handled.
NFL_COMPOSITE_STATS = {
    "RUSH_REC_YARDS": {"rushing_yards": 1.0, "receiving_yards": 1.0},
    "PASS_RUSH_YARDS": {"passing_yards": 1.0, "rushing_yards": 1.0},
    # A field goal is 3 and an extra point is 1, so this is exact rather than
    # an approximation - no need to model 50+ yarders separately unless a book
    # starts pricing them differently.
    "KICKING_POINTS": {"field_goals_made": 3.0, "extra_points_made": 1.0},
    # Half PPR, the format most prop markets quote:
    #   0.1 / rushing + receiving yard, 0.5 / reception, 6 / rush or rec TD,
    #   0.04 / passing yard, 4 / passing TD, -2 / interception.
    # Fumbles lost are usually -2 as well, included here for completeness.
    # Full-point PPR - the default fantasy market. Same scoring as the DFS
    # apps' fantasy score (1 per catch; interceptions and fumbles lost -1),
    # so the numbers line up with theirs. Two-point conversions
    # (+2) aren't in the box scores we store, so a game with one reads 2 low.
    "FANTASY_SCORE": {
        "rushing_yards": 0.1,
        "receiving_yards": 0.1,
        "receptions": 1.0,
        "rushing_tds": 6.0,
        "receiving_tds": 6.0,
        "passing_yards": 0.04,
        "passing_tds": 4.0,
        "interceptions": -1.0,
        "fumbles_lost": -1.0,
    },
    "FANTASY_HALF_PPR": {
        "rushing_yards": 0.1,
        "receiving_yards": 0.1,
        "receptions": 0.5,
        "rushing_tds": 6.0,
        "receiving_tds": 6.0,
        "passing_yards": 0.04,
        "passing_tds": 4.0,
        "interceptions": -2.0,
        "fumbles_lost": -2.0,
    },
}

# Correlation between components of a composite, used to combine their sds.
#
# Not fitted - stated as an assumption, because fitting it needs a joint
# distribution the backtest doesn't currently produce. The direction is what
# matters and it is not in doubt: a player's own stat lines move together
# within a game (more snaps lifts everything) while game script pushes rushing
# and receiving apart. 0.3 is a deliberately mild positive figure, which sits
# between "independent" (too tight) and "perfectly correlated" (too wide).
#
# Being explicit about this because the resulting sd feeds a probability the
# user sees. If those probabilities turn out miscalibrated on composites
# specifically, THIS constant is the first thing to look at.
NFL_COMPOSITE_CORRELATION = 0.3


def is_composite_stat(prop_type: str) -> bool:
    return (prop_type or "").upper() in NFL_COMPOSITE_STATS


# Binary market. Handled apart from every list above because it has no line
# and no over/under - see nfl_anytime_td_probability.
NFL_ANYTIME_TD = "ANYTIME_TD"


def is_binary_stat(prop_type: str) -> bool:
    return (prop_type or "").upper() == NFL_ANYTIME_TD


# Every market the app offers beyond the raw columns.
NFL_DERIVED_STATS = [*NFL_RATE_STATS, *NFL_COMPOSITE_STATS, NFL_ANYTIME_TD]


# Which markets make sense for which position.
#
# The prop list used to be one flat set shown to everyone, so a kicker's card
# offered RECEIVING_YARDS and a quarterback's offered FIELD_GOALS_MADE - every
# one of them projecting a confident 0.0, because the player genuinely never
# accumulates that stat. Scoping the list is what makes adding kicker markets
# viable at all.
#
# Quarterbacks keep rushing markets (mobile QBs are a real market) and backs
# keep receiving ones (pass-catching backs likewise). Receivers don't get
# rushing: end-arounds are too rare to price.
NFL_PROPS_BY_POSITION = {
    "QB": [
        "PASSING_YARDS", "PASSING_TDS", "INTERCEPTIONS", "PASS_ATTEMPTS",
        "PASS_COMPLETIONS", "COMPLETION_PCT", "LONGEST_PASS", "RUSHING_YARDS",
        "RUSHING_ATTEMPTS", "RUSHING_TDS",
        # Pass + rush yards is a real QB market; anytime TD counts only the
        # rushing ones, which is why a pocket passer will show near the floor.
        "PASS_RUSH_YARDS", "ANYTIME_TD", "FANTASY_SCORE",
    ],
    "RB": [
        "RUSHING_YARDS", "RUSHING_ATTEMPTS", "YARDS_PER_CARRY", "RUSHING_TDS", "LONGEST_RUSH",
        "TARGETS", "RECEPTIONS", "RECEIVING_YARDS", "RECEIVING_TDS",
        "FUMBLES_LOST",
        "RUSH_REC_YARDS", "ANYTIME_TD", "FANTASY_SCORE",
    ],
    "WR": [
        "TARGETS", "RECEPTIONS", "RECEIVING_YARDS", "RECEIVING_TDS",
        "LONGEST_RECEPTION",
        # Receivers take the occasional end-around, so rush+rec is offered -
        # RUSHING_YARDS alone still isn't, being too rare to price on its own.
        "RUSH_REC_YARDS", "ANYTIME_TD", "FANTASY_SCORE",
    ],
    "TE": [
        "TARGETS", "RECEPTIONS", "RECEIVING_YARDS", "RECEIVING_TDS",
        "LONGEST_RECEPTION",
        "RUSH_REC_YARDS", "ANYTIME_TD", "FANTASY_SCORE",
    ],
    "K": [
        "FIELD_GOALS_MADE", "FIELD_GOALS_ATTEMPTED", "EXTRA_POINTS_MADE",
        # No ANYTIME_TD and no fantasy score: a kicker scoring a touchdown is
        # a trick play once a decade, and kickers aren't in fantasy lineups
        # under this scoring.
        "KICKING_POINTS",
    ],
}

# Position -> group. FB is a running back for market purposes.
NFL_POSITION_GROUP = {
    "QB": "QB", "RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE", "K": "K",
}


def nfl_props_for_position(position: str):
    """
    Markets worth offering for a position, or everything when it's unknown.

    Falling back to the full list rather than an empty one matters: an
    unrecognised position should cost precision, not leave the player with no
    markets at all and no way to bet them.
    """
    group = NFL_POSITION_GROUP.get((position or "").upper())
    return NFL_PROPS_BY_POSITION.get(group, list(NFL_VALID_PLAYER_STATS.keys()))


def cv_corrected_sd(sd: float, projected: float, config) -> float:
    """
    Adjust the predictive sd by how VOLATILE the player looks, not just by a
    flat multiplier.

    What the measurement says (RECEIVING_YARDS, n=541, walk-forward):

        sd(z) overall             0.805
        sd(z) steady (low cv)     0.91
        sd(z) mid                 0.74
        sd(z) volatile (high cv)  0.74

    z = (actual - projected) / sd, so sd(z) = 1 means the sd was right. Every
    group is BELOW 1: the sd is too large everywhere, and much too large for
    volatile players. To land on 1, steady needs about x0.91 and volatile
    about x0.74.

    That rules out the obvious fix. Shrinking each player's coefficient of
    variation toward the market mean would RAISE the steady group's sd and
    push it further from 1 - the correction has to move both groups down,
    volatile further.

    So the form here is a level term and a slope term:

        sd' = sd * cv_level * (cv_ref / cv) ** cv_slope

    cv_slope = 0 reduces to a flat multiplier (the current behaviour when
    cv_level is 1.0 too). Positive cv_slope pulls high-cv players down harder,
    which is the shape the table above asks for.

    DELIBERATELY NOT FITTED HERE. Four previous attempts on this market -
    busts, compounding, a too-small sd, and player heterogeneity - each looked
    obviously right and each was wrong. The parameters are exposed so
    `analysis/backtest.py --sweep` decides the values and the paired bootstrap
    decides whether it is worth keeping at all. Defaults are the identity, so
    this is inert until a sweep says otherwise.

    It also has to beat an awkward fact: the sweep currently prefers HIGHER
    sd_inflation (1.50 scores better than 1.35 on calibration error), because
    calErr is n-weighted and the populous buckets are the low-probability
    ones. A correction that fixes the top buckets while spoiling those will
    look worse on the headline number and still be the right change - which is
    why the per-bucket table matters more than calErr here.
    """
    level = getattr(config, "cv_level", 1.0) or 1.0
    slope = getattr(config, "cv_slope", 0.0) or 0.0
    if level == 1.0 and slope == 0.0:
        return sd
    if sd <= 0 or projected <= 0:
        return sd

    reference = getattr(config, "cv_reference", 0.0) or 0.0
    adjusted = sd * level
    if slope and reference > 0:
        cv = sd / projected
        if cv > 0:
            adjusted *= (reference / cv) ** slope
    # Never let the correction collapse the interval or blow it up - both
    # would be worse than the flat multiplier it replaces.
    return max(sd * 0.4, min(sd * 2.0, adjusted))


@dataclass(frozen=True)
class NFLProjectionConfig:
    recent_games: int = 10          # ~half a season
    opponent_games: int = 4
    half_life: float = 4.0
    k_opponent: float = 6.0
    k_location: float = 4.0
    # UNDER SUSPICION. In the NFL this term is the player's own last four
    # meetings with that franchise - which can span five years and two coaching
    # staffs. The defence sweep measured turning it off, and it was the single
    # best result in the table: MAE 17.19 -> 17.03 and bias +0.94 -> +0.59,
    # P=1.00, on top of whatever the defence adjustment contributes (the two
    # effects are additive, -0.124 and -0.149 summing to the -0.276 observed).
    #
    # Left on for now because it does help calibration (4.10 -> 4.23 when
    # removed) and because one stat isn't enough to delete a term. It deserves
    # its own sweep across several stats before being cut. The NBA version is
    # fine - there the same test came back noise (P=0.34), which makes sense in
    # a league where teams meet three or four times a season.
    w_opponent: float = 0.60
    w_location: float = 0.50
    skewed_probability: bool = True
    # Fitted on NFL data, NOT copied from the NBA engine (which uses 1.20).
    # All three stats agreed independently on 1.35, each with a smooth minimum:
    #   receiving yards  3.90 / 3.77 / 3.50 / 3.93  (inflation 1.10-1.50)
    #   passing yards    3.94 / 3.35 / 2.87 / 4.09
    #   rushing yards    5.10 / 4.43 / 3.74 / 4.00
    # NFL needing more widening than NBA matches a 17-game season with higher
    # per-game variance.
    sd_inflation: float = 1.35

    # --- cv-dependent sd correction (see cv_corrected_sd) -----------------
    #
    # Identity by default: 1.0 / 0.0 leaves the sd exactly as sd_inflation
    # made it. These exist so the backtest can decide the shape rather than
    # me asserting it - the last four confident diagnoses on this market were
    # all wrong, so this one ships only if the paired bootstrap says so.
    # MEASURED AND NOT SHIPPED. Left at the identity deliberately.
    #
    # `--cv-sweep` on 800 games, RECEIVING_YARDS and RUSHING_YARDS:
    #
    #   slope 0.25  fixed the residuals it was built to fix -
    #               sd(z) 0.894 -> 0.972, and the cv split flattened from
    #               0.91/0.74/0.74 to 1.00/0.89/1.00
    #   slope 0.25  did NOT fix the 80-100% buckets, which were the reason
    #               for building it: -9.2 / -11.2 became -9.2 / -9.3
    #   calErr      3.21 -> 2.97 and 3.07 -> 2.91. Small, consistent in
    #               direction, and with no significance test behind it.
    #
    # So the variance scale was genuinely mis-set and is now measurably
    # better, and the top buckets are still broken - which means they were
    # never a variance-scale problem. Shipping a knob for a 0.2 calErr gain
    # while the target metric sits unmoved is how a project accumulates
    # settings nobody can justify later.
    #
    # slope 0.25 is a real candidate. Revisit once the environment layer
    # lands, when the projections themselves have changed and this can be
    # re-measured against a model that is actually different.
    #
    # RE-MEASURED 1 Oct 2026 (--cv-sweep --games 3000, current model) and
    # still not shipped. The identity is now the BEST calibrated on receiving
    # yards (calErr 2.78; slope 0.25 2.98, level 0.90 3.62), rushing is a wash
    # (3.03 vs 2.92-3.02), passing too small to judge (n=253). The split
    # that motivated it has mostly closed: sd(z) by cv is now 1.00 / 0.95 /
    # 0.90 on receiving (was 0.91 / 0.74 / 0.74). Nothing to correct.
    cv_level: float = 1.0
    cv_slope: float = 0.0
    # Reference coefficient of variation. 0.79 is the de-inflated sd/mean the
    # RECEIVING_YARDS backtest implies (sigma ~20.7 against a mean of 26.2),
    # used as the pivot the slope rotates around - a player at exactly this
    # cv is unaffected by the slope term.
    cv_reference: float = 0.79

    # --- Game environment (core/environment.py) ---------------------------
    #
    # IMPLIED TOTALS: MEASURED, HARMFUL, NOT SHIPPED (w_environment = 0.0).
    # WIND: MEASURED, SHIPPED (w_wind = 1.0).
    #
    # History: the first sweep had nflverse's spread sign inverted (positive
    # spread_line = HOME favoured) and was invalid. The second, on the fixed
    # sign, used newest-first sampling - `--games 800` is only ~60 games, the
    # first weeks of 2026, which contain no outdoor game above 15 mph - so
    # wind never fired and implied totals were measured on three weeks.
    #
    # Third run (22 Sept 2026), paired bootstrap vs the live config:
    #
    #   --sample spread --games 2000     RECEIVING (n~1140)    RUSHING (n~620)
    #                                    dMAE       P          dMAE       P
    #     implied 0.25                   +0.037    0.25        +0.067    0.15
    #     implied 0.50                   +0.152    0.06        +0.161    0.09
    #     implied 0.75                   +0.311    0.01 *      +0.279    0.04 *
    #     implied 1.00                   +0.439    0.00 *      +0.383    0.02 *
    #     wind 1.00                      -0.019    0.98 *      (rushing not wind-scaled)
    #
    #   --sample windy (outdoor, >15 mph), receiving n=414:
    #     wind 1.00                      -0.350    1.00 *   bias +5.79 -> +4.85
    #
    # Implied totals now fail cleanly: worse in both markets, monotonic in the
    # weight, significant from 0.75. The likeliest reason is double counting -
    # a player's own recent output already reflects how good his offence is,
    # so scaling it by the offence's implied total counts that twice (bias
    # climbs with the weight, +1.94 -> +2.43). The untested variant that would
    # avoid it: scale by the implied total RELATIVE TO the team's own average
    # implied total over the same window, not relative to the league.
    #
    # Wind passes: parameters (15 mph, 0.8%/mph, floor 0.88) were set before
    # any measurement, not fitted, so the windy sample is a genuine test. It
    # helps where it acts and is invisible elsewhere (-0.02 overall, because
    # only ~5% of games are windy). Caveats: player-games within one game are
    # correlated, so the bootstrap P overstates certainty somewhat; and
    # windy-game receiving is still over-projected (+4.85), so the effect may
    # be stronger than 0.8%/mph - but raising it would be fitting, and needs a
    # season split (fit 2021-23, test 2024-25), not a sweep on the same games.
    #
    # LIVE CAVEAT, CONFIRMED (22 Sept 2026): the backtest reads game-time
    # wind, and nflverse only fills `wind` after a game is played - 0 of 240
    # upcoming games had it. So in production this was the identity.
    # FIXED Dec 2026: football/weather.py writes the NWS forecast onto
    # upcoming outdoor games and live projections read it (KC @ BUF, 26 Nov:
    # Allen projected 248 in heavy wind, threw 81).
    #
    # This was the change with the best mechanism - the first input describing
    # a game before it is played - and it joins shrinkage, recency decay,
    # per-minute rates, role weighting and the cv correction. The honest read
    # is that this model is near its ceiling on box-score inputs: MAE 20.09
    # against a noise floor of 17.71.
    #
    # Kept rather than deleted because the plumbing is correct and tested, and
    # because the null result is worth preserving - the next person to think
    # "surely Vegas totals would help" can read this instead of rebuilding it.
    # --- availability multiplier (see core/availability.py) ---------------
    #
    # MEASURED AND NOT SHIPPED. Left at 0.0, the identity.
    #
    # This was the one that looked different. The effect was measured BEFORE
    # the feature was built - Questionable players who still played produced
    # at 0.907 +/- 0.026 of their own season mean, 3.56 sigma, n=1033, with
    # receiving and rushing agreeing to within 0.004. Two independent samples
    # landing on the same number is exactly the evidence the previous six
    # changes never had.
    #
    # It did not survive a walk-forward split (analysis/validate_availability.py):
    #
    #     fit  2022-23   0.867 +/- 0.034   [0.801, 0.934]   3.91 sigma
    #     test 2024-25   0.958 +/- 0.041   [0.878, 1.038]   1.02 sigma
    #
    # The test CI includes 1.0, so the effect cannot be demonstrated out of
    # sample, and the fitted 0.867 falls outside it. Recombining the periods
    # returns 0.904 - i.e. the original 3.56 sigma was one half of the sample
    # carrying the other, which pooling cannot show you.
    #
    # The two periods differ by only 1.71 sigma, so they are NOT proven
    # different; the honest statement is that 2024-25 alone cannot establish
    # the effect, not that the effect is absent. The criterion was set before
    # the data was seen and it was not met, so this stays off.
    #
    # One result did survive, and is recorded because it is the obvious place
    # to restart: base-weighted bias on flagged rows improved either way
    # (receiving +2.77 -> -0.82, rushing +4.43 -> +0.38), which means the
    # suppression is concentrated in HIGH-BASELINE players while the unweighted
    # ratio averages them with low-baseline ones. A factor that scales with
    # projection size might be real where a flat one is not. That is a new
    # hypothesis from post-hoc data and needs its own out-of-sample test, not
    # a config change.
    #
    # NOTE this weight does NOT gate the Out/Doubtful filter, which is not a
    # model parameter and stays on - see _availability_status.
    w_availability: float = 0.0
    w_environment: float = 0.0
    environment_clip_low: float = 0.85
    environment_clip_high: float = 1.20
    # Wind suppression of passing/receiving/kicking. SHIPPED (Sept 2026) -
    # see the wind note in the environment comment above. Identity indoors,
    # at or below the threshold, and whenever wind is NULL.
    w_wind: float = 1.0
    wind_threshold: float = 15.0

    # --- Player movement / role change ------------------------------------
    #
    # Fitted on 814 held-out NFL player-games RESTRICTED to players who changed
    # team or workload (analysis/backtest.py --role-sweep --only-moved). Over
    # the full population these are no-ops, so measuring there would have
    # averaged the effect away.
    #
    #                            MAE     dMAE      P     calErr
    #   no role adjustment      13.48       -       -      5.44
    #   team discount 0.40      13.41   -0.061   0.97      5.43   <- chosen
    #   team discount 0.20      13.39   -0.089   0.96      5.45
    #   exclude old team        13.35   -0.121   0.93      5.72
    #   usage only (0.60)       13.41   -0.064   0.88      5.60
    #   usage only (1.00)       13.35   -0.125   1.00      5.73
    #   both (0.40 + 0.60)      13.38   -0.098   0.93      5.84
    #
    # Two findings drove the settings below.
    #
    # 1. The team discount is a small but real gain and the ONLY variant that
    #    doesn't damage calibration. 0.20 and 0.40 are indistinguishable
    #    (dMAE differs by 0.03 with calErr differing by 0.02); 0.40 is the more
    #    conservative of the two. Excluding old-team games outright scored the
    #    best raw MAE but wasn't significant and cost 0.3 of calibration - the
    #    two-game-sample problem showing up as predicted.
    #
    # 2. USAGE WEIGHTING IS OFF FOR NFL. It improves MAE (significantly, at
    #    scale 1.00) while making calibration worse in every variant - 5.44 up
    #    to 5.73, and 6.17 when aggressive. Accuracy here is already ~1.15 above
    #    an irreducible noise floor of 12.20, so a 0.13-yard MAE gain is not
    #    worth a third of a calibration point when the whole point of the
    #    projection is the probability attached to a line. It stays implemented
    #    and switchable because the sweep only tested receiving yards.
    #
    # NBA reaches the opposite conclusion on both parameters - see
    # basketball/projection_engine.py. They are fitted separately for the same
    # reason sd_inflation is.
    team_change_discount: float = 0.40
    # None disables usage weighting. When set, it's the relative gap at which a
    # game's weight decays by 1/e: 0.6 means a game at half (or 1.5x) the
    # current snap count keeps e^-1 of its weight.
    usage_scale: float | None = None
    # How many of the most recent games define "current" workload. Short on
    # purpose - a role change is exactly the case where the old average is
    # wrong, so the reference must react faster than the baseline does.
    usage_reference_games: int = 3
    # Floor so a single unusual game is discounted, never erased.
    usage_floor: float = 0.25

    # --- Games cut short (injury, ejection, benching) ----------------------
    #
    # A game where his snaps fell below early_exit_ratio x his median snaps is
    # counted at early_exit_weight instead of full weight, and left out of the
    # spread (sd). None = off. Off until --early-exit-sweep says otherwise:
    # the NFL usage weighting above looked obviously right too and measured
    # worse on calibration. core/projection_math.early_exit_flags.
    early_exit_ratio: float | None = None
    early_exit_weight: float = 0.0

    # --- Role-conditioned form (football/roles.py) -------------------------
    #
    # Build the form window from games in the player's CURRENT role (starter
    # vs backup, by position-specific usage), and when he has few games in
    # that role, shrink toward the league average for that position and role
    # with weight role_prior_k games. A first-time starter (Malik Willis,
    # Oct 2026) is otherwise projected off his backup games.
    # MEASURED 5 Oct 2026 (--role-window-sweep --only-role-change, 3000
    # games) and NOT shipped: worse on the slice it was built for.
    #   rushing yds   MAE +4.6 to +5.6, P<=0.01; calErr 4.8 -> 13-15
    #   receiving yds MAE +2.3 to +3.2, P=0.00;  calErr 4.7 -> 13-14
    #   passing yds   MAE -13 to -17 but n=35, P~0.8 (noise); bias +34 -> -51,
    #                 calErr 4.8 -> 19
    # Likely causes: the snap/touch bars mislabel rotational players who sit
    # near them, and building the spread from a handful of role games makes
    # the sd far too tight. A narrower QB-only version needs more QB changes
    # than the data has. Starter IDENTIFICATION (main._nfl_usage) and depth
    # overrides are separate and live.
    role_window: bool = False
    role_prior_k: float = 4.0
    # QB only: a QB who starts NOW but was mostly a backup over his last 10
    # games is projected from his last 10 STARTER games (15+ attempts, up to
    # 3 seasons back) instead. Mac Jones, Nov 2026: 61.7 projected passing
    # yards vs a 211.5 line, from 7 backup games of 0-5 yards.
    # PASSED its pre-registered test 30 Nov 2026 (docs/ABSENCE-ANALYSIS-PLAN.md,
    # "QB role change"; analysis/qb_role_test.py, 42 player-games):
    #   passing yds  MAE 134.8 -> 110.6, +24.2 [1.8, 44.2]; calErr 33.9 -> 18.2
    #   completions +2.8, attempts +4.9 (both CIs > 0); TDs no change
    qb_starter_lookback: bool = True
    qb_lookback_seasons: int = 3

    # --- Teammates out (football/redistribution.py) -----------------------
    # 0 = off; 1 = the full proportional redistribution of absent teammates'
    # targets/carries.
    #
    # MEASURED 5 Oct 2026 (--redistribution-sweep --only-teammate-out
    # --sample spread, 3000 games) and NOT shipped:
    #   receiving yds  n=78  x0.5 MAE +0.62, x1.0 +1.30, both P=0.03;
    #                        bias +2.4 -> +4.4 / +6.3; calErr 3.9 -> 6.3 / 7.7
    #   receptions     n=79  +0.02 / +0.06, noise
    #   rushing yds    n=6   too few to judge
    # It pushes already-slightly-high projections higher: an absent player's
    # targets don't all reach the remaining regulars (backups, a run-heavier
    # plan, a worse offence). A v2 would need with/without splits per team -
    # samples this small say to leave it.
    w_redistribution: float = 0.0
    # "proportional" = v1 above; "learned" = v2, the pooled fit in
    # core/absence.py (item 27b); "tiered" = v3, the share x volume model by
    # absentee tier and role (football/tiered.py) under test per
    # docs/ABSENCE-ANALYSIS-PLAN.md phase 2 A. w_redistribution scales any.
    #
    # v2 MEASURED 3 Nov 2026 and NOT shipped: the target fit itself didn't
    # beat "no change" on the held-out season (alpha same position 0.17,
    # everyone -0.19 -> 0; MAE 1.762 -> 1.767, P=0.22), and the projection
    # backtest was noise (receiving yds dMAE -0.06/-0.12, P=0.67, n=52).
    redistribution_mode: str = "proportional"
    # Look up absent teammates even when not applying them - the backtest's
    # --only-teammate-out slice needs every config scored on the same games.
    # Off live: three queries per projection for nothing.
    track_teammates: bool = False

    # --- Opposing defence -------------------------------------------------
    #
    # Fitted on 2,419 held-out NFL player-games (--defense-sweep):
    #
    #                            MAE     dMAE      P     calErr    bias
    #   no defence adjustment   17.31       -       -      3.99   +1.27
    #   w=0.25                  17.24   -0.067   1.00      4.12   +1.10
    #   w=0.50                  17.19   -0.124   1.00      4.10   +0.94
    #   w=0.75                  17.14   -0.170   1.00      4.28   +0.78
    #   w=1.00                  17.11   -0.200   1.00      4.26   +0.62
    #   w=0.50, window 4        17.21   -0.099   1.00      3.87   +0.97  <- chosen
    #   w=0.50, window 10       17.17   -0.142   1.00      3.98   +0.93
    #   w=0.50, k=2             17.16   -0.150   1.00      4.26   +0.86
    #   w=0.50, k=8             17.22   -0.093   1.00      4.07   +1.04
    #   defence, no vs-opponent 17.03   -0.276   1.00      4.23   +0.59
    #
    # This is the largest effect any change to this model has produced. The
    # NBA equivalent is worth 0.05 of MAE; here it's 0.20 at full weight, and
    # crucially the BIAS falls monotonically from +1.27 to +0.62. The model was
    # systematically over-projecting, and about half of that was not knowing
    # who the player was facing.
    #
    # The window matters more than the weight, and not monotonically: at w=0.50
    # a 4-game window calibrates at 3.87 and a 10-game one at 3.98, both BETTER
    # than the 3.99 baseline, while the 6-game default sits at 4.10. Some of
    # that spread is noise, but 4 games wins on calibration outright while
    # still taking 0.099 off MAE at P=1.00 - the only configuration here that
    # improves both. That's what's chosen.
    #
    # Higher weights buy more accuracy for worse calibration (w=1.00: another
    # 0.10 of MAE for 0.39 of calErr). Same trade rejected for the same reason
    # as NBA: the model is 1.25 above an irreducible noise floor of 15.78, so
    # there is little accuracy left to win, and a line is judged on its
    # probability.
    #
    # NOT TESTED: w=0.75 or w=1.00 combined with the 4-game window. The sweep
    # varied window only at w=0.50, so that corner is unexplored.
    defense_games: int = 4
    # Shrinkage, as elsewhere: with k=4 a three-game sample carries 3/7 of its
    # raw signal. k=2 and k=8 were both worse on calibration.
    k_defense: float = 4.0
    w_defense: float = 0.50
    # A defence conceding a third of league average for four games is a
    # scheduling artefact far more often than it's real. Bound the multiplier.
    defense_clip_low: float = 0.75
    defense_clip_high: float = 1.30

    # --- Defence by position and role (item 3d; football/defense_vs_position.py)
    #
    # "team"      the factor above: yards allowed per game, team level.
    # "position"  REPLACES it (never stacks): what this defence allowed to
    #             this player's bucket (QB / RB / WR1 / WR2+ / TE), each past
    #             game measured against those players' own baselines
    #             (schedule-adjusted), shrunk toward the prior season.
    # Same w_defense and clip either way, so the two compare on equal terms.
    # Stays "team" until the paired bootstrap says otherwise:
    #     python analysis/backtest.py --league nfl --dvp-sweep --games 3000
    defense_mode: str = "team"
    # Per stat column, overriding defense_mode: ("receiving_yards", "position"),
    # ... Modes: "team", "position", "none". A tuple of pairs, not a dict, so
    # the config stays hashable and its version hash stable.
    #
    # First --dvp-sweep (Oct 2026, 3000 games, sample "recent"), dMAE vs
    # team-level, paired:
    #                       position k=8           no defence
    #   receiving yards     -0.079  P=0.96         +0.011  P=0.38
    #   targets             -0.011  P=0.98         -0.008  P=0.96
    #   receptions          +0.002  P=0.27 noise   +0.002  noise
    #   rushing yards       -0.073  P=0.87 noise   -0.114  P=0.96
    #   passing yards       -0.221  P=0.67 noise   -0.350  P=0.72 (n=255)
    # Position-level helps the pass-catching markets; for rushing the
    # team-level factor is measurably WORSE than nothing. Candidate mix =
    # DVP_MIXED below; it goes live only if it holds on --sample spread.
    defense_mode_by_stat: tuple = ()
    dvp_window: int = 6           # current-season games, recency-weighted
    dvp_k: float = 4.0            # n/(n+k) away from the prior-season factor
    dvp_prior_carry: float = 0.5  # how much of last season's factor survives
    # 1.0 = total (volume x efficiency). Below 1 keeps less of the volume
    # (game-script) part; lower it if the Vegas-total layer is switched on.
    dvp_w_volume: float = 1.0


# The mix the first sweep points to (see defense_mode_by_stat): position-level
# for pass-catching markets, no defence factor for rushing, team-level kept
# for passing (too few QB samples to decide).
DVP_MIXED = (
    ("receiving_yards", "position"), ("receptions", "position"), ("targets", "position"),
    ("receiving_tds", "position"), ("longest_reception", "position"),
    ("rushing_yards", "none"), ("rushing_attempts", "none"), ("rushing_tds", "none"),
    ("longest_rush", "none"),
)

DEFAULT_CONFIG = NFLProjectionConfig()

# A configuration with both movement adjustments off, for A/B in the backtest.
NO_ROLE_CONFIG = NFLProjectionConfig(team_change_discount=1.0, usage_scale=None)


@session_memo
def _team_abbr(db: Session, team_id) -> str:
    return db.query(NFLTeam.team_abbr).filter(NFLTeam.id == team_id).scalar()


@session_memo
def _player_team_abbr(db: Session, player_id) -> str:
    return db.query(NFLPlayer.team_abbr).filter(NFLPlayer.id == player_id).scalar()


# Both fetchers below:
#
#   * `contains_eager(NFLPlayerGameStats.game)` - they already JOIN nfl_games,
#     but without this the ORM throws the joined rows away and lazy-loads
#     `stat.game` again, one SELECT per row, the first time anything reads
#     `s.game.home_team_abbr`. That was 380 of the 646 queries in one player's
#     summary (38 projections x 10 games).
#   * `@session_memo` - the same player's last ten games were fetched once per
#     market, and composites re-fetched them for each component. See
#     core/request_cache.py.
@session_memo
def _fetch_recent(db: Session, player_id: str, limit: int, as_of=None):
    q = (
        db.query(NFLPlayerGameStats)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .options(contains_eager(NFLPlayerGameStats.game))
        .filter(NFLPlayerGameStats.player_id == player_id)
    )
    if as_of is not None:
        q = q.filter(NFLGame.game_date < as_of)
    return q.order_by(desc(NFLGame.game_date)).limit(limit).all()


@session_memo
def _fetch_vs_opponent(db: Session, player_id: str, opponent_abbr: str, player_abbr: str,
                       limit: int, as_of=None):
    q = (
        db.query(NFLPlayerGameStats)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .options(contains_eager(NFLPlayerGameStats.game))
        .filter(
            NFLPlayerGameStats.player_id == player_id,
            or_(NFLGame.home_team_abbr == opponent_abbr, NFLGame.away_team_abbr == opponent_abbr),
        )
    )
    # Exclude games the player played FOR that team, which would otherwise
    # match every one of his games from that spell.
    if player_abbr and player_abbr == opponent_abbr:
        return []
    if as_of is not None:
        q = q.filter(NFLGame.game_date < as_of)
    return q.order_by(desc(NFLGame.game_date)).limit(limit).all()


def _position_defense(db: Session, player_id, opponent_team_id: int, stat_col: str, as_of,
                      config: "NFLProjectionConfig"):
    """(factor, n games, bucket) from football/defense_vs_position.py."""
    from football import defense_vs_position as dvp
    if not config.w_defense:
        return 1.0, 0, None
    position = roles.position_of(db, player_id)
    override = None
    if as_of is None and position == "WR":
        # Depth overrides describe today's depth chart, so only live - and
        # only receivers need them (WR1 vs WR2+).
        override = roles._team_overrides(db, _player_team_abbr(db, player_id)).get(str(player_id))
    t = dvp.table(db, as_of)
    bucket = t.bucket_of(player_id, position, as_of, override)
    f, n, _ = dvp.factor(db, _team_abbr(db, opponent_team_id), bucket, stat_col, as_of, config)
    return f, n, bucket


def _defense_multiplier(db: Session, opponent_team_id: int, stat_col: str, as_of,
                        config: "NFLProjectionConfig", column_map=None) -> float:
    """
    Scale factor for the defence being faced, 1.0 when unknown or disabled.

    Returns (factor, n_samples). n_samples is what distinguishes "this defence
    is average" from "we have no idea" - both produce a 1.0 factor, and only
    the second is a problem worth surfacing.

    Returns 1.0 rather than raising for any stat with no defensive counterpart
    (fumbles lost, sacks) - an unadjusted projection is right, a guessed
    adjustment is not.
    """
    if not config.w_defense:
        return 1.0, 0

    column_map = column_map or defense.NFL_PLAYER_DEFENSE_COLUMN
    column = column_map.get(stat_col)
    if column is None:
        return 1.0, 0

    allowed = [v for v in defense.nfl_allowed(
        db, opponent_team_id, column, config.defense_games, as_of) if v is not None]
    league = defense.nfl_league_average(db, column, as_of)
    factor = defense_factor(
        allowed, league,
        k=config.k_defense,
        weight=config.w_defense,
        half_life=config.half_life,
        clip=(config.defense_clip_low, config.defense_clip_high),
    )
    return factor, len(allowed)


@session_memo
def _environment_game(db: Session, player_id: str, opponent_team_id: int,
                      is_home: bool, as_of):
    """The fixture being projected, or None. Memoized per request: a player
    summary projects ~25 markets against the same game, and this used to be
    looked up once per market."""
    opponent_abbr = _team_abbr(db, opponent_team_id)
    if not opponent_abbr:
        return None

    if as_of is not None:
        # Backtest: the fixture is pinned by its date and the OPPONENT alone.
        # A team plays once a day, so that is unique - and it doesn't depend
        # on the player's current roster entry, which is wrong for anyone
        # traded since and used to silently return the identity for them.
        side = NFLGame.away_team_abbr if is_home else NFLGame.home_team_abbr
        game = (db.query(NFLGame)
                .filter(NFLGame.game_date == as_of, side == opponent_abbr)
                .first())
    else:
        team_abbr = _player_team_abbr(db, player_id)
        if not team_abbr:
            return None
        home_abbr = team_abbr if is_home else opponent_abbr
        away_abbr = opponent_abbr if is_home else team_abbr
        game = (
            db.query(NFLGame)
            .filter(NFLGame.home_team_abbr == home_abbr,
                    NFLGame.away_team_abbr == away_abbr,
                    NFLGame.home_score.is_(None))
            .order_by(NFLGame.game_date)
            .first()
        )
    return game


def _environment_multipliers(db: Session, player_id: str, opponent_team_id: int,
                             is_home: bool, stat_col: str, as_of,
                             config: NFLProjectionConfig):
    """
    (environment, wind) multipliers for the game being projected.

    Both default to 1.0 - no configured weight, no posted line, or a market
    that shouldn't scale all return the identity.

    Finding the game
    ----------------
    `as_of` IS the game date during a backtest, so the fixture is looked up by
    (date, the two teams) rather than by "the player's next game". That keeps
    the walk-forward discipline intact: the row found is the one being
    predicted, and only its PRE-GAME columns are read.

    In live use as_of is None and the next unplayed fixture between the two
    sides is used instead.
    """
    if not (config.w_environment or config.w_wind):
        return 1.0, 1.0
    if not (environment.scales_with_environment(stat_col)
            or environment.scales_with_wind(stat_col)):
        return 1.0, 1.0

    game = _environment_game(db, player_id, opponent_team_id, is_home, as_of)
    if game is None:
        return 1.0, 1.0

    totals = environment.implied_team_totals(game.total_line, game.spread_line)
    env_multiplier = 1.0
    if totals and environment.scales_with_environment(stat_col):
        home_implied, away_implied = totals
        implied = home_implied if is_home else away_implied
        env_multiplier = environment.environment_factor(
            implied, weight=config.w_environment,
            clip=(config.environment_clip_low, config.environment_clip_high),
        )

    wind_multiplier = 1.0
    # Backtests read game-time wind (what the wind test used). Live, nflverse
    # has none until after kickoff, so the NWS forecast stands in
    # (football/weather.py) - without it this was the identity in production.
    from football import weather
    wind = game.wind if as_of is not None else weather.live_wind(game)
    if environment.scales_with_wind(stat_col):
        wind_multiplier = environment.wind_factor(
            wind, game.roof, weight=config.w_wind,
            threshold=config.wind_threshold,
        )

    return env_multiplier, wind_multiplier


@session_memo
def _fixture(db: Session, opponent_team_id: int, team_abbr: str, as_of):
    """The game being projected: the opponent's game on as_of (backtest), or
    its next unplayed one (live), narrowed to the player's team when known."""
    opponent_abbr = _team_abbr(db, opponent_team_id)
    if not opponent_abbr:
        return None
    query = db.query(NFLGame).filter(
        or_(NFLGame.home_team_abbr == opponent_abbr,
            NFLGame.away_team_abbr == opponent_abbr)
    )
    if team_abbr:
        query = query.filter(or_(NFLGame.home_team_abbr == team_abbr,
                                 NFLGame.away_team_abbr == team_abbr))
    if as_of is not None:
        return query.filter(NFLGame.game_date == as_of).first()
    return query.filter(NFLGame.home_score.is_(None)).order_by(NFLGame.game_date).first()


@session_memo
def _availability_status(db: Session, player_id: str, opponent_team_id: int,
                         team_abbr: str, as_of):
    """
    The player's pre-game designation for the fixture being projected, or None.

    Finding the fixture
    -------------------
    By the OPPONENT's game on that date, not by the player's own team. A team
    plays at most one game per date, so (opponent, date) identifies the fixture
    uniquely, and it sidesteps a bug that `_environment_multipliers` still has:
    that function resolves the fixture through the player's CURRENT team, which
    is the wrong team for anyone who has since moved, silently returning the
    identity for exactly the players whose situation changed most.

    `team_abbr` is used only to disambiguate, and is the team on the player's
    most recent stat row rather than his current roster entry.

    Backtest safety
    ---------------
    When `as_of` is set we are backtesting, and only rows the seeder marked
    `as_of_safe` are readable - those whose report timestamp strictly predates
    kickoff. A status modified after kickoff may describe what happened IN the
    game, and reading it would leak the outcome into the prediction.

    In live use `as_of` is None, the game has not been played, and every row is
    pre-game by definition, so the flag is not applied.
    """
    game = _fixture(db, opponent_team_id, team_abbr, as_of)
    if game is None or game.season is None or game.week is None:
        return None

    row = db.query(NFLInjury).filter(
        NFLInjury.player_id == player_id,
        NFLInjury.season == game.season,
        NFLInjury.week == game.week,
    )
    if as_of is not None:
        row = row.filter(NFLInjury.as_of_safe.is_(True))
    row = row.first()
    return row.report_status if row else None


def qb_starts_now(db: Session, player_id: str, team_abbr: Optional[str], as_of=None) -> bool:
    """Is he his team's starting QB for the next game, from what's known before it?
    Live: a depth override if one is set. Otherwise (and always in a backtest):
    he led the team in pass attempts in its previous game."""
    if not team_abbr:
        return False
    if as_of is None:
        rank = roles._team_overrides(db, team_abbr).get(str(player_id))
        if rank is not None:
            return rank == 1
    q = (db.query(NFLGame.id).join(NFLPlayerGameStats, NFLPlayerGameStats.game_id == NFLGame.id)
         .filter(NFLPlayerGameStats.team_abbr == team_abbr, NFLGame.home_score.isnot(None)))
    if as_of is not None:
        q = q.filter(NFLGame.game_date < as_of)
    last = q.order_by(desc(NFLGame.game_date)).first()
    if last is None:
        return False
    leader = (db.query(NFLPlayerGameStats.player_id)
              .filter(NFLPlayerGameStats.game_id == last[0], NFLPlayerGameStats.team_abbr == team_abbr)
              .order_by(desc(NFLPlayerGameStats.pass_attempts)).first())
    return bool(leader) and str(leader[0]) == str(player_id)


def _qb_starter_window(db: Session, player_id: str, recent, config, as_of=None):
    """The QB starter-lookback window (config.qb_starter_lookback), or None to keep `recent`."""
    if roles.position_of(db, player_id) != "QB":
        return None
    bar = roles.STARTER_BAR["QB"][1]
    if 2 * sum(1 for s in recent if (s.pass_attempts or 0) >= bar) >= len(recent):
        return None                       # mostly starter games already
    team = next((s.team_abbr for s in recent if getattr(s, "team_abbr", None)), None)
    if not qb_starts_now(db, player_id, team, as_of):
        return None
    end = as_of or clock.sports_today()
    q = (db.query(NFLPlayerGameStats).join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
         .options(contains_eager(NFLPlayerGameStats.game))
         .filter(NFLPlayerGameStats.player_id == player_id, NFLPlayerGameStats.pass_attempts >= bar,
                 NFLGame.game_date < end, NFLGame.game_date >= end - timedelta(days=365 * config.qb_lookback_seasons)))
    starts = q.order_by(desc(NFLGame.game_date)).limit(config.recent_games).all()
    return starts if len(starts) >= 3 else None


def project_nfl_player_stat(db: Session, player_id: str, opponent_team_id: int, stat_col: str,
                            is_home: bool, as_of=None, config: NFLProjectionConfig = DEFAULT_CONFIG):
    recent = _fetch_recent(db, player_id, config.recent_games, as_of)
    if not recent:
        return None
    qb_lookback = False
    if config.qb_starter_lookback:
        starts = _qb_starter_window(db, player_id, recent, config, as_of)
        if starts:
            recent, qb_lookback = starts, True

    opponent_abbr = _team_abbr(db, opponent_team_id)
    if not opponent_abbr:
        return None

    # Prefer the team recorded on each stat row; fall back to the player's
    # current team only for rows seeded before team_abbr existed.
    current_abbr = _player_team_abbr(db, player_id)
    team_for = lambda s: getattr(s, "team_abbr", None) or current_abbr
    player_abbr = current_abbr

    get = lambda s: getattr(s, stat_col, 0) or 0
    recent_values = [get(s) for s in recent]

    # --- Player movement and role change ----------------------------------
    #
    # `recent` is most-recent-first, so recent[0] is the player's latest game -
    # the best available statement of who he plays for and how much he plays
    # NOW. Both adjustments below are measured against that, not against the
    # season-long average, because a role change is precisely the case where
    # the season-long average is the thing that's wrong.
    #
    # Worked example. A tight end who was second string for four seasons signs
    # elsewhere and starts. Without this, his baseline is dominated by years of
    # 20-snap games and the projection lands near his backup output no matter
    # how he has played since moving. With it, the old team's games are
    # discounted AND the low-snap games fade, so the handful of starter-workload
    # games carry the projection.
    latest_team = next((getattr(s, "team_abbr", None) for s in recent
                        if getattr(s, "team_abbr", None)), None) or current_abbr
    same_team_flags = [
        None if getattr(s, "team_abbr", None) is None
        else (getattr(s, "team_abbr") == latest_team)
        for s in recent
    ]

    snaps = [getattr(s, "offense_snaps", None) for s in recent]
    early_exits = early_exit_flags(snaps, config.early_exit_ratio)
    # A game he left early isn't evidence of a smaller role, so it doesn't
    # define "current" workload either.
    recent_snaps = [u for u, cut in list(zip(snaps, early_exits))[: config.usage_reference_games]
                    if u and not cut]
    usage_reference = statistics.mean(recent_snaps) if recent_snaps else None
    pool_snaps = [u for u in snaps if u]
    # >1 means the player is playing more now than over the window as a whole.
    usage_shift = (
        usage_reference / statistics.mean(pool_snaps)
        if usage_reference and pool_snaps else None
    )

    weights = combine_weights(
        decayed_weights(len(recent), config.half_life),
        team_weights(same_team_flags, config.team_change_discount),
        usage_weights(snaps, usage_reference, config.usage_scale, config.usage_floor),
        [config.early_exit_weight if cut else 1.0 for cut in early_exits],
    )
    if weights and not any(w > 0 for w in weights):
        # Every game flagged can't happen with a median reference, but a
        # projection must never vanish because of this rule.
        weights = [1.0] * len(weights)

    # Role: computed always (the backtest slices on it), applied only when on.
    position = roles.position_of(db, player_id)
    game_roles = [roles.game_role(position, s, cut) for s, cut in zip(recent, early_exits)]
    current_role = roles.current_role(db, player_id, latest_team, game_roles)
    role_changed = roles.role_changed(current_role, game_roles)
    role_games = sum(1 for r in game_roles if r == current_role)
    role_prior = None
    if config.role_window and current_role and position in roles.ROLE_POSITIONS:
        if role_games:
            weights = [w if r == current_role else 0.0 for w, r in zip(weights, game_roles)]
        role_prior = roles.league_average(db, position, stat_col, current_role, as_of)

    baseline = weighted_mean(recent_values, weights)
    if role_prior is not None and baseline is not None:
        # Few games in this role -> lean on what players in it usually do.
        k = config.role_prior_k
        n = role_games
        baseline = (n * (baseline if n else 0.0) + k * role_prior) / (n + k)
    if baseline is None:
        return None

    # "How we got here" (core/breakdown.py). Every step below goes through
    # wf.to() and uses the value it returns, so the breakdown IS the
    # calculation rather than a description of it.
    wf = Waterfall(f"Last {len(recent_values)} games", statistics.mean(recent_values))
    role_note = None
    if any(flag is False for flag in same_team_flags):
        role_note = "earlier games for another team count less"
    elif usage_shift is not None and abs(usage_shift - 1.0) > 0.1:
        role_note = f"playing {'more' if usage_shift > 1 else 'less'} lately ({usage_shift:.0%} of his usual snaps)"
    if role_prior is not None:
        role_bit = (f"as a {current_role}: {role_games} game{'s' if role_games != 1 else ''} in this role, "
                    f"blended with the {position} {current_role} average")
        role_note = f"{role_note}; {role_bit}" if role_note else role_bit
    n_cut = sum(early_exits)
    if n_cut:
        cut_note = (f"{n_cut} game{'s' if n_cut > 1 else ''} cut short "
                    f"(left early) counted at {config.early_exit_weight:.0%}")
        role_note = f"{role_note}; {cut_note}" if role_note else cut_note
    wf.to("form", "Recent games weighted up", baseline, note=role_note)

    vs_opponent = _fetch_vs_opponent(
        db, player_id, opponent_abbr, player_abbr, config.opponent_games, as_of
    )
    # Games cut short are left out of the context samples too, or the 18-yard
    # game would come back in through "history vs" and home/away.
    cut_game_ids = {s.game_id for s, cut in zip(recent, early_exits) if cut}
    if role_prior is not None:
        # Off-role games are left out of the context samples too, or the
        # backup games come back in through "history vs" and home/away.
        cut_game_ids |= {s.game_id for s, r in zip(recent, game_roles) if r != current_role}
    opp_values = [get(s) for s in vs_opponent if s.game_id not in cut_game_ids
                  and (role_prior is None or roles.game_role(position, s) == current_role)]

    # Home/away resolved per game from the team the player was actually on,
    # so a trade no longer misattributes his history.
    location_values = [
        get(s) for s in recent
        if s.game_id not in cut_game_ids and s.game and (
            (s.game.home_team_abbr == team_for(s)) if is_home
            else (s.game.away_team_abbr == team_for(s))
        )
    ]

    opponent_delta = shrunk_delta(opp_values, baseline, config.k_opponent, config.half_life)
    location_delta = shrunk_delta(location_values, baseline, config.k_location, config.half_life)

    wf.to("opponent", f"History vs {opponent_abbr}",
          baseline + config.w_opponent * opponent_delta,
          note=f"{len(opp_values)} past meeting{'s' if len(opp_values) != 1 else ''}" if opp_values else None)
    projected = wf.to("location", "Home games" if is_home else "Road games",
                      max(0.0, baseline + config.w_opponent * opponent_delta + config.w_location * location_delta))

    # --- Opposing defence --------------------------------------------------
    # Applied last, as a multiplier on the finished projection, because it
    # scales an expected level rather than shifting it: a defence conceding 20%
    # below league average should take 20% off a 100-yard back and 20% off a
    # 40-yard one, not the same flat amount off both.
    #
    # Note this is NOT what `opponent_delta` above does. That term is the
    # player's own history against this franchise - often four meetings across
    # five years, against a defence that has since changed staff and personnel.
    # This term is how the defence has actually been playing lately, against
    # everyone.
    defense_bucket = None
    mode = dict(config.defense_mode_by_stat).get(stat_col, config.defense_mode)
    if mode == "none":
        defense_multiplier, defense_samples = 1.0, 0
    elif mode == "position":
        defense_multiplier, defense_samples, defense_bucket = _position_defense(
            db, player_id, opponent_team_id, stat_col, as_of, config)
    else:
        defense_multiplier, defense_samples = _defense_multiplier(
            db, opponent_team_id, stat_col, as_of, config
        )
    projected = wf.to("defense", f"{opponent_abbr} defence"
                      + (f" vs {defense_bucket}s" if defense_bucket else ""),
                      max(0.0, projected * defense_multiplier),
                      factor=defense_multiplier,
                      note=("vs what the players it faced usually get" if defense_bucket else None))

    # --- Game environment -------------------------------------------------
    #
    # Applied after the defence adjustment and multiplicatively, for the same
    # reason: it scales the level rather than shifting it, and a team facing a
    # weak defence in a shootout should get both effects.
    #
    # Identity unless a weight is configured AND the game carries a posted
    # line, so this is inert on any fixture the book hasn't priced and on any
    # config that hasn't opted in.
    env_multiplier, wind_multiplier = _environment_multipliers(
        db, player_id, opponent_team_id, is_home, stat_col, as_of, config
    )
    projected = wf.to("environment", "Vegas game total", max(0.0, projected * env_multiplier),
                      factor=env_multiplier)
    wind_note = None
    if wind_multiplier != 1.0:
        g = _environment_game(db, player_id, opponent_team_id, is_home, as_of)
        mph = (g.wind if as_of is not None or g.wind is not None else g.forecast_wind) if g else None
        if mph is not None:
            wind_note = f"{mph:.0f} mph {'forecast' if as_of is None and g.wind is None else 'at kickoff'}"
    projected = wf.to("wind", "Wind", max(0.0, projected * wind_multiplier), factor=wind_multiplier,
                      note=wind_note)

    # --- Availability -----------------------------------------------------
    #
    # The only input here that says anything about whether the player will be
    # on the field. Measured before it was built (see core/availability.py):
    # Questionable players who still played produced at 0.907 +/- 0.026 of
    # their own season mean, 3.56 sigma, combining receiving and rushing.
    #
    # Deliberately NOT validated by pooled MAE. Designations touch 4.1% of
    # rows, so a perfect adjustment moves pooled MAE by ~0.011 yards - nine
    # times smaller than changes already dismissed as noise. It is validated
    # on the flagged subset out-of-sample instead. What it changes is bet
    # selection: a 9.3% inflated mean shifts P(over) near the line by 8-10
    # points, which is the difference between a bet worth making and one
    # that is not.
    #
    # `Out` and `Doubtful` are NOT handled here. Suppressing their projection
    # by some factor would be pretending to know what a player who will not
    # play is going to produce. Availability is a filter, applied by the
    # caller via availability.is_unavailable(), not a multiplier.
    # The STATUS lookup is unconditional; only the MULTIPLIER is weighted.
    #
    # These were originally both behind `if config.w_availability`, which was
    # wrong and would have quietly broken the filter the moment the weight
    # went to zero: `is_unavailable` would have come back False for every
    # ruled-out player, and Top Picks would have started recommending them
    # again with nothing in the output saying why.
    #
    # Whether a player is Out is a FACT about the fixture. Whether to scale a
    # projection by 0.907 is a MODEL PARAMETER. Only the second is something a
    # sweep gets to turn off.
    availability_status = _availability_status(
        db, player_id, opponent_team_id, team_for(recent[0]), as_of
    )
    availability_multiplier = availability.availability_factor(
        availability_status, stat_col.upper(), weight=config.w_availability
    )
    projected = wf.to("availability", f"Injury report: {availability_status}" if availability_status
                      else "Injury report", max(0.0, projected * availability_multiplier),
                      factor=availability_multiplier)

    # Teammates out: their share of targets/carries goes to whoever's left.
    raw_boost, absent, raw_sd = 1.0, [], 1.0
    if config.w_redistribution or config.track_teammates:
        fixture = _fixture(db, opponent_team_id, team_for(recent[0]), as_of)
        if config.redistribution_mode == "tiered":
            # v3 (docs/ABSENCE-ANALYSIS-PLAN.md phase 2 A): targets stats only.
            if redistribution.pool_for(stat_col) == "targets":
                from football import tiered
                raw_boost, absent, raw_sd = tiered.boost(db, player_id, team_for(recent[0]), fixture, as_of)
        elif config.redistribution_mode == "learned":
            raw_boost, absent, raw_sd = redistribution.learned_boost(
                db, player_id, team_for(recent[0]), stat_col, fixture, as_of)
        else:
            raw_boost, absent = redistribution.boost(db, player_id, team_for(recent[0]), stat_col, fixture, as_of)
    redistribution_factor = 1 + config.w_redistribution * (raw_boost - 1)
    redistribution_sd = 1 + config.w_redistribution * (raw_sd - 1)
    if absent and config.w_redistribution:
        who = ", ".join(f"{a['name']} ({a['status']})" for a in absent[:3])
        projected = wf.to("teammates", "Teammate out: more targets expected", projected * redistribution_factor,
                          factor=redistribution_factor, note=f"{who} out")

    # A partial game says nothing about how widely his FULL games vary.
    full_values = [v for v, cut, r in zip(recent_values, early_exits, game_roles)
                   if not cut and (role_prior is None or r == current_role)] or recent_values
    sd = dispersion(full_values, fallback_mean=projected) * config.sd_inflation
    sd = cv_corrected_sd(sd, projected, config) * redistribution_sd

    home_values = [get(s) for s in recent if s.game and s.game.home_team_abbr == team_for(s)]
    away_values = [get(s) for s in recent if s.game and s.game.away_team_abbr == team_for(s)]

    return {
        "projected": projected,
        "sd": sd,
        "recent_values": recent_values,
        "recent_avg": round(statistics.mean(recent_values), 1) if recent_values else 0.0,
        "vs_opponent_avg": round(statistics.mean(opp_values), 1) if opp_values else "N/A",
        "home_avg": round(statistics.mean(home_values), 1) if home_values else (
            round(statistics.mean(recent_values), 1) if recent_values else 0.0),
        "away_avg": round(statistics.mean(away_values), 1) if away_values else (
            round(statistics.mean(recent_values), 1) if recent_values else 0.0),
        "games_in_pool": len(recent) + len(vs_opponent),
        "breakdown": wf.result(),
        # Newest first, as fetched. The UI draws them oldest -> newest with
        # the line across, so a user sees how often this player clears it.
        "recent_games": [
            {
                "date": s.game.game_date.isoformat() if s.game and s.game.game_date else None,
                "opponent": (s.game.away_team_abbr if s.game.home_team_abbr == team_for(s)
                             else s.game.home_team_abbr) if s.game else None,
                "is_home": bool(s.game and s.game.home_team_abbr == team_for(s)),
                "value": round(float(get(s)), 1),
                # Lets the chart mark where last season's games begin.
                "season": s.game.season if s.game else None,
                # Left early; counted at early_exit_weight (config).
                "cut_short": bool(cut),
                "snaps": getattr(s, "offense_snaps", None),
            }
            for s, cut in zip(recent, early_exits)
        ],
        "early_exits": n_cut,
        "current_role": current_role,
        "role_changed": role_changed,
        "qb_lookback": qb_lookback,
        "role_games": role_games,
        # Absent teammates whose share was redistributed (always computed, so
        # the backtest can slice on it; applied only with w_redistribution).
        "teammates_out": absent,
        "redistribution_factor": round(redistribution_factor, 3),
        # Surfaced so the backtest can slice on "did this player actually move
        # or change role", which is the only population these adjustments can
        # affect. Averaged over everyone they are diluted to nothing.
        "team_changed": any(flag is False for flag in same_team_flags),
        "usage_reference": usage_reference,
        "usage_shift": usage_shift,
        "games_with_current_team": sum(1 for f in same_team_flags if f is not False),
        # Surfaced so the UI can say "faces a defence conceding 18% below
        # average" instead of the number simply being lower than the player's
        # form suggests, with no explanation.
        "defense_multiplier": round(defense_multiplier, 3),
        # Zero means the adjustment had NOTHING to work with. That is not the
        # same as a league-average defence, and conflating the two is how a
        # whole parameter sweep came back identical across every setting.
        "defense_samples": defense_samples,
        "defense_bucket": defense_bucket,
        "position": position,
        # Surfaced so the UI can show a badge and Top Picks can filter, rather
        # than the number simply being lower with no stated reason. None means
        # no designation on the report - which is the normal case and is NOT
        # the same as "confirmed healthy".
        "availability_status": availability_status,
        "availability_multiplier": round(availability_multiplier, 3),
        "is_unavailable": availability.is_unavailable(availability_status),
    }


def recent_series(db: Session, player_id: str, value_fn, config, as_of=None):
    """
    The last-N-games strip for markets that aren't one column - combos,
    rates, touchdowns. Each game's value is computed FROM THAT GAME'S ROW
    (rush + rec yards summed per game, completions / attempts per game), then
    windowed - never stitched together from separately windowed components.
    Same N and order as every other market: the player's last
    config.recent_games appearances, newest first, crossing into last season
    when this one is short (each game carries its season).
    """
    rows = _fetch_recent(db, player_id, config.recent_games, as_of)
    out = []
    for s in rows:
        g = s.game
        team = getattr(s, "team_abbr", None)
        v = value_fn(s)
        if v is None:
            continue
        out.append({
            "date": g.game_date.isoformat() if g and g.game_date else None,
            "opponent": (g.away_team_abbr if g.home_team_abbr == team else g.home_team_abbr) if g else None,
            "is_home": bool(g and g.home_team_abbr == team),
            "value": round(float(v), 1),
            "season": g.season if g else None,
        })
    return out


def project_nfl_rate_stat(db: Session, player_id: str, opponent_team_id: int, prop_type: str,
                          is_home: bool, as_of=None, config: NFLProjectionConfig = DEFAULT_CONFIG):
    """
    A ratio of two projected counting stats - completion percentage today.

    Why this isn't just another column
    ----------------------------------
    The obvious implementation is to store a per-game completion % and average
    it like everything else. That is wrong, and not subtly: it weights a
    5-attempt game exactly as heavily as a 45-attempt one.

        3/5   in a blowout   =  60.0%
        30/40 in a normal game = 75.0%
        average of the rates   = 67.5%
        actual rate (33/45)    = 73.3%

    Nearly six points of error from one garbage-time appearance. So the
    numerator and denominator are projected separately - each through the full
    recency / role / opponent blend that every other stat gets - and divided at
    the end. A ratio of expectations, not an expectation of ratios.

    Uncertainty is binomial rather than inherited from the two projections. At
    `n` attempts a proportion `p` has standard error sqrt(p(1-p)/n), which is
    the right shape: a QB attempting 40 passes has a far more predictable
    completion rate than one attempting 8. Propagating the counting-stat sds
    instead would report a wider band for a busy QB, which is backwards.

    The observed game-to-game spread is used as a floor, because a real QB's
    rate also moves with defence and weather - more variation than coin flips
    alone would produce.
    """
    numerator_col, denominator_col, scale, kind = NFL_RATE_STATS[(prop_type or "").upper()]

    numerator = project_nfl_player_stat(
        db, player_id, opponent_team_id, numerator_col, is_home, as_of=as_of, config=config
    )
    denominator = project_nfl_player_stat(
        db, player_id, opponent_team_id, denominator_col, is_home, as_of=as_of, config=config
    )
    if numerator is None or denominator is None:
        return None

    attempts = denominator["projected"]
    if attempts is None or attempts <= 0:
        # A QB projected to attempt no passes has no completion rate. Returning
        # 0% would read as "never completes a pass" rather than "not
        # applicable", and would price a prop on it.
        return None

    rate = (numerator["projected"] / attempts) * scale
    observed = _observed_rate_sd(db, player_id, numerator_col, denominator_col,
                                 scale, config, as_of)
    if kind == "ratio":
        # Unbounded: no binomial shape. Observed spread, floored so a back
        # with three steady games isn't priced as a certainty.
        rate = max(rate, 0.0)
        sd = max(observed or 0.0, 0.25 * rate, 0.5)
    else:
        # Clamp before computing the SE: a blend can land slightly outside
        # [0, 1] on a tiny sample, and p(1-p) goes negative there.
        rate = min(max(rate, 0.0), scale)
        p = rate / scale
        binomial_sd = ((p * (1 - p) / attempts) ** 0.5) * scale
        # Observed dispersion of the player's own per-game rates is a floor:
        # real rates move with defence and weather too.
        sd = max(binomial_sd, observed or 0.0)

    return {
        "projected": rate,
        "sd": sd,
        "attempts": attempts,
        "recent_avg": round(rate, 1),
        "vs_opponent_avg": numerator["vs_opponent_avg"],
        "home_avg": numerator["home_avg"],
        "away_avg": numerator["away_avg"],
        "games_in_pool": min(numerator["games_in_pool"], denominator["games_in_pool"]),
        # Per-game rate, for the strip only - the projection above is the
        # attempt-weighted ratio, never an average of these.
        "recent_games": recent_series(
            db, player_id,
            lambda r: (getattr(r, numerator_col, 0) or 0) / den * scale
            if (den := (getattr(r, denominator_col, 0) or 0)) else None,
            config, as_of),
    }


def _observed_rate_sd(db, player_id, numerator_col, denominator_col, scale, config, as_of):
    """Spread of the player's actual per-game rates, ignoring tiny samples."""
    recent = _fetch_recent(db, player_id, config.recent_games, as_of)
    rates = []
    for row in recent or []:
        attempts = getattr(row, denominator_col, 0) or 0
        # Under ~5 attempts a single pass swings the rate by 20 points, which
        # is noise about the sample rather than about the player.
        if attempts < 5:
            continue
        rates.append(((getattr(row, numerator_col, 0) or 0) / attempts) * scale)
    if len(rates) < 2:
        return None
    return statistics.stdev(rates)


def project_nfl_composite_stat(db: Session, player_id: str, opponent_team_id: int,
                               prop_type: str, is_home: bool, as_of=None,
                               config: NFLProjectionConfig = DEFAULT_CONFIG):
    """
    A weighted sum of several projected columns - rush + receiving yards,
    kicking points, a fantasy score.

    Each component is projected on its own so it keeps its own recency decay,
    role weighting and opponent adjustment. Summing the raw per-game values
    first and projecting the total would collapse all of that into one series.

    Combining the uncertainty is the part worth care. For weights w and
    component sds s, with a common pairwise correlation r:

        var = SUM(w_i^2 * s_i^2) + r * SUM_{i != j}(w_i * w_j * s_i * s_j)

    At r = 0 that is the independent case, which is too tight: a player's
    lines move together because they all depend on how much he plays. At
    r = 1 it is the sum of the sds, which is too wide: game script trades
    rushing against receiving. NFL_COMPOSITE_CORRELATION sits between, and is
    an assumption rather than a fitted value - stated plainly there.

    Components a player never accumulates are skipped rather than counted as
    zero, so a running back's fantasy score isn't dragged by a passing-yards
    projection of nothing. A player with NO usable component returns None.
    """
    weights = NFL_COMPOSITE_STATS[(prop_type or "").upper()]

    total = 0.0
    recent_total = 0.0
    terms = []          # (weight * sd) per component, for the variance
    games_in_pool = None
    home_avg = away_avg = 0.0
    vs_opponent = "N/A"
    # Availability is a property of the PLAYER, so it is identical across
    # every component and taken from whichever one reports first. It has to be
    # carried out of here explicitly: each component already has the 0.907
    # factor applied to its own mean, but `is_unavailable` would otherwise be
    # absent from the composite's result dict - and Top Picks filters on that
    # flag, so a ruled-out player would be dropped from RECEIVING_YARDS while
    # still surfacing on RUSH_REC_YARDS.
    availability_status = None
    is_unavailable = False

    for stat_col, weight in weights.items():
        part = project_nfl_player_stat(
            db, player_id, opponent_team_id, stat_col, is_home,
            as_of=as_of, config=config,
        )
        if part is None:
            continue
        # A component the player genuinely never records (a receiver's passing
        # yards) contributes nothing and, importantly, no variance either.
        if (part["recent_avg"] or 0) <= 0 and (part["projected"] or 0) <= 0:
            continue

        total += weight * part["projected"]
        recent_total += weight * (part["recent_avg"] or 0)
        terms.append(abs(weight) * part["sd"])

        if games_in_pool is None:
            games_in_pool = part["games_in_pool"]
            home_avg, away_avg = part["home_avg"], part["away_avg"]
            vs_opponent = part["vs_opponent_avg"]
        if availability_status is None:
            availability_status = part.get("availability_status")
            is_unavailable = part.get("is_unavailable", False)

    if not terms:
        return None

    r = NFL_COMPOSITE_CORRELATION
    variance = sum(t * t for t in terms)
    for i, a in enumerate(terms):
        for b in terms[i + 1:]:
            variance += 2 * r * a * b
    sd = variance ** 0.5

    return {
        "projected": max(0.0, total),
        "sd": sd,
        # Summed per game, then windowed (recent_series).
        "recent_games": recent_series(
            db, player_id, lambda r: sum(w * (getattr(r, c, 0) or 0) for c, w in weights.items()),
            config, as_of),
        "recent_avg": round(recent_total, 1),
        "vs_opponent_avg": vs_opponent,
        "home_avg": home_avg,
        "away_avg": away_avg,
        "games_in_pool": games_in_pool or 0,
        "availability_status": availability_status,
        "is_unavailable": is_unavailable,
    }


def poisson_over(lam: float, line: float) -> float:
    """
    P(X > line) for X ~ Poisson(lam), with a half-point line.

    Touchdowns are a small count, not a continuous quantity, so the Gamma the
    rest of the app uses is the wrong shape here - it would happily assign
    probability to 1.4 touchdowns. A Poisson puts the mass on the integers
    where it belongs.

        P(X > line) = 1 - SUM(i = 0..floor(line)) e^-lam * lam^i / i!

    A line of 0.5 gives P(X >= 1), which IS the anytime market. 1.5 gives
    P(X >= 2), 2.5 gives P(X >= 3). So "anytime" is not a special case - it
    is this function at its lowest line, which is why the market scales to
    "over 1.5 TDs" without a second code path.
    """
    if lam <= 0:
        return 0.0
    k = int(math.floor(line))
    if k < 0:
        return 1.0
    # Sum the PMF up to k, iteratively so lam^i and i! never overflow.
    cumulative = 0.0
    term = math.exp(-lam)          # i = 0
    for i in range(k + 1):
        if i:
            term *= lam / i
        cumulative += term
    return max(0.0, min(1.0, 1 - cumulative))


def nfl_td_probability(db: Session, player_id: str, opponent_team_id: int,
                       is_home: bool, line: float = None, as_of=None,
                       config: NFLProjectionConfig = DEFAULT_CONFIG):
    """
    P(the player scores MORE THAN `line` touchdowns), and the expected count.

    `line` defaults to 0.5, which is the "anytime touchdown" market - at least
    one. Pass 1.5 for two or more, 2.5 for three. The market scales because
    the underlying model is a distribution over the count, not a yes/no answer
    bolted on.

    Why a Poisson rather than the engine's usual Gamma: touchdowns are a small
    integer count of rare events. The Gamma is continuous and right-skewed,
    which suits yards and badly misprices a quantity that can only be 0, 1, 2.

    lambda is projected rushing + receiving TDs. Passing TDs are excluded
    deliberately - a quarterback who throws one does not score it, and books
    price this as the player reaching the end zone himself. A rushing QB still
    qualifies through his rushing TDs.

    Returns (probability, lambda) or None when there's no scoring history to
    project from at all.
    """
    if line is None:
        line = 0.5

    total = 0.0
    found = False
    for stat_col in ("rushing_tds", "receiving_tds"):
        part = project_nfl_player_stat(
            db, player_id, opponent_team_id, stat_col, is_home,
            as_of=as_of, config=config,
        )
        if part is None:
            continue
        found = True
        total += max(0.0, part["projected"] or 0.0)

    if not found:
        return None

    probability = poisson_over(total, line)
    # A player who has never scored gets a floor rather than a flat 0%: the
    # event is unlikely, not impossible, and quoting 0% on a market a book
    # prices at +1200 would be wrong in a way users would notice. Only applied
    # at the anytime line - "3+ touchdowns" for a player who has never scored
    # really is near enough to zero.
    if line < 1:
        probability = max(probability, 0.01)
    return probability, total


# Kept as an alias: nothing outside this module should need to know the
# function grew a line parameter.
def nfl_anytime_td_probability(db: Session, player_id: str, opponent_team_id: int,
                               is_home: bool, as_of=None,
                               config: NFLProjectionConfig = DEFAULT_CONFIG):
    return nfl_td_probability(db, player_id, opponent_team_id, is_home,
                              line=0.5, as_of=as_of, config=config)


def _context_column(prop: str, position: Optional[str]) -> Optional[str]:
    """The one stat a market's defence context line talks about."""
    if prop in NFL_VALID_PLAYER_STATS:
        return NFL_VALID_PLAYER_STATS[prop]
    parts = NFL_COMPOSITE_STATS.get(prop) or {}
    prefer = {"QB": "passing_yards", "RB": "rushing_yards"}.get(position or "", "receiving_yards")
    if prefer in parts:
        return prefer
    return next((c for c in ("receiving_yards", "rushing_yards", "passing_yards") if c in parts), None)


def defense_context(db: Session, player_id: str, opponent_team_id: int, prop: str, as_of=None,
                    config: NFLProjectionConfig = DEFAULT_CONFIG) -> Optional[dict]:
    """"Allows the 4th-most receiving yards to WRs (last 6 games)" for the
    overlay - plus the schedule-adjusted figure against this player's role.
    Context, never a reason for a projection to fail."""
    from football import defense_vs_position as dvp
    try:
        position = roles.position_of(db, player_id)
        col = _context_column(prop, position)
        if not col:
            return None
        cfg = config if config.defense_mode == "position" else replace(config, defense_mode="position")
        adjusted, _, bucket = _position_defense(db, player_id, opponent_team_id, col, as_of, cfg)
        return dvp.context(db, _team_abbr(db, opponent_team_id), position, col, as_of,
                           adjusted=adjusted, bucket=bucket)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️  defence context unavailable: {type(exc).__name__}: {exc}")
        db.rollback()
        return None


def get_nfl_player_projection(db: Session, player_id: str, opponent_team_id: int, prop_type: str,
                              is_home: bool = True, line: float = None, direction: str = None,
                              as_of=None, config: NFLProjectionConfig = DEFAULT_CONFIG):
    prop = (prop_type or "").upper()
    rate_stat = prop in NFL_RATE_STATS

    # Binary market: no line, no over/under, so it returns early with a
    # probability rather than a projection and an interval.
    if prop == NFL_ANYTIME_TD:
        # A line is optional. Without one this is the anytime market (0.5,
        # meaning at least one); with one it scales - 1.5 asks for two or more.
        td_line = float(line) if line is not None else 0.5
        outcome = nfl_td_probability(
            db, player_id, opponent_team_id, is_home, line=td_line,
            as_of=as_of, config=config,
        )
        if outcome is None:
            return {"error": f"No scoring history for player {player_id}"}
        probability, expected = outcome
        # UNDER is the complement, same as every other market. "Under 1.5 TDs"
        # is a real bet (at most one) and must not silently return the over.
        if direction and str(direction).upper() == "UNDER":
            probability = 1 - probability
        # A COUNT market like any other (Oct 2026): projected TDs per game,
        # a Poisson ladder at 0.5 / 1.5 / 2.5 / 3.5 so a 1.5 line prices as
        # "2 or more", and the last-N strip of actual rush + rec TDs.
        lines = [0.5, 1.5, 2.5, 3.5]
        probs = [poisson_over(expected, ln) for ln in lines]
        probs[0] = max(probs[0], 0.01)
        best = min(range(len(lines)), key=lambda i: (abs(probs[i] - 0.5), lines[i]))
        ladder = {"fair_line": lines[best], "fair_p_over": round(probs[best], 3), "start": 0.5, "step": 1.0,
                  "over_pct": [as_likelihood(x)["percentage"] for x in probs],
                  "under_pct": [as_likelihood(1 - x)["percentage"] for x in probs]}
        strip = recent_series(db, player_id, lambda r: (r.rushing_tds or 0) + (r.receiving_tds or 0),
                              config, as_of)
        actual_avg = round(statistics.mean(g["value"] for g in strip), 2) if strip else round(expected, 2)
        return NFLPlayerProjectionResponse(
            projected_stat=round(expected, 2),
            upper_bound=round(expected + expected ** 0.5, 2),
            lower_bound=round(max(0.0, expected - expected ** 0.5), 2),
            likelihood=as_likelihood(probability),
            fair_line=ladder["fair_line"],
            ladder=ladder,
            recent_games=strip,
            analysis=NFLPlayerAnalysis(
                recent_avg=actual_avg,
                vs_opponent_avg="N/A",
                home_avg=0.0,
                away_avg=0.0,
                games_in_pool=len(strip),
            ),
        )

    if rate_stat:
        result = project_nfl_rate_stat(
            db, player_id, opponent_team_id, prop, is_home, as_of=as_of, config=config
        )
        ceiling = NFL_RATE_STATS[prop][2] if NFL_RATE_STATS[prop][3] == "proportion" else None
    elif prop in NFL_COMPOSITE_STATS:
        result = project_nfl_composite_stat(
            db, player_id, opponent_team_id, prop, is_home, as_of=as_of, config=config
        )
        ceiling = None
    else:
        stat_col = NFL_VALID_PLAYER_STATS.get(prop)
        if not stat_col:
            return {"error": f"Invalid prop_type '{prop_type}'."}
        result = project_nfl_player_stat(
            db, player_id, opponent_team_id, stat_col, is_home, as_of=as_of, config=config
        )
        ceiling = None

    if result is None:
        return {"error": f"No recent game data for player {player_id}"}

    projected, sd = result["projected"], result["sd"]

    likelihood = None
    if line is not None and direction is not None:
        # Previously this counted how many of the last 10 games cleared the
        # line, which ignored the projection entirely and quantised to 10%.
        #
        # The skew correction is for counting stats: non-negative, right-
        # tailed, so a Gamma fits and a Normal overstates P(over). A percentage
        # is neither - bounded at both ends and roughly symmetric about the
        # player's true rate - so the Gamma is the wrong family and is forced
        # off here.
        #
        # Honest about the size of this: at a typical 66% +/- 6 the two agree
        # to about a point (Gamma 48.8% vs Normal 50.0% at the mean), because
        # that distribution sits far enough from zero to be nearly symmetric
        # anyway. It matters for a poor or low-volume passer, where the Gamma's
        # skew is real and wrong. Cheap to get right either way.
        likelihood = as_likelihood(
            hit_probability(projected, sd, float(line), direction,
                            skewed=False if rate_stat else config.skewed_probability,
                            # Uses this market's MEASURED residual shape when
                            # one has been fitted; falls back to the Gamma.
                            market=prop)
        )

    # Same family and market as the single-line price above, so a ladder
    # rung and a request for that exact line always agree.
    ladder = probability_ladder(
        projected, sd,
        skewed=False if rate_stat else config.skewed_probability,
        market=prop,
    )

    upper = projected + sd
    lower = max(0, projected - sd)
    if ceiling is not None:
        # A completion percentage cannot exceed 100, and an interval that says
        # otherwise undermines every number next to it.
        upper = min(upper, ceiling)

    return NFLPlayerProjectionResponse(
        projected_stat=round(projected, 1),
        upper_bound=round(upper, 1),
        lower_bound=round(lower, 1),
        likelihood=likelihood,
        fair_line=ladder["fair_line"] if ladder else None,
        ladder=ladder,
        consistency=consistency.rate("nfl", prop, projected, sd),
        defense_context=defense_context(db, player_id, opponent_team_id, prop, as_of, config),
        breakdown=result.get("breakdown"),
        recent_games=result.get("recent_games"),
        analysis=NFLPlayerAnalysis(
            recent_avg=result["recent_avg"],
            vs_opponent_avg=result["vs_opponent_avg"],
            home_avg=result["home_avg"],
            away_avg=result["away_avg"],
            games_in_pool=result["games_in_pool"],
            # .get(), not [], because composite and rate projections build
            # their own result dicts and do not all carry these keys.
            availability_status=result.get("availability_status"),
            availability_multiplier=result.get("availability_multiplier"),
            is_unavailable=result.get("is_unavailable", False),
            current_role=result.get("current_role"),
            role_changed=result.get("role_changed"),
            qb_lookback=result.get("qb_lookback"),
        ),
    )
