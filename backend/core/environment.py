# backend/core/environment.py
#
# Game environment as a projection input: how much scoring, and therefore how
# much volume, this particular game is expected to produce.
#
# Why this is a different KIND of change
# --------------------------------------
# Every other input the engine reads is one of the subject's own box scores.
# Recency decay, shrinkage, per-minute rates and role weighting all reweight
# that same history, and this project has measured all four as worth roughly
# nothing. The one change that did help - the opponent-defence adjustment -
# was the one that added information from outside the subject's own past.
#
# This is in that second category. A posted total says something about the
# game in front of the player that no amount of re-slicing his last ten games
# can recover.
#
# The arithmetic
# --------------
# A sportsbook posts two numbers: a total (combined points) and a spread. Those
# determine each side's expected score exactly:
#
#     home_total = total/2 + spread/2
#     away_total = total/2 - spread/2
#
# using nflverse's sign convention, where spread_line is POSITIVE when the
# home team is favoured ("This lines up with the result column", i.e. home
# score minus away score - nflreadr's schedules dictionary). A 47.5 total
# with the home side favoured by 3 (spread_line +3) gives 25.25 and 22.25.
#
# SIGN FIX, Sept 2026: this originally had the convention backwards (it
# assumed NEGATIVE = home favoured), so every implied total went to the wrong
# side - the favourite's offence was marked DOWN. The environment sweep run on
# that code found accuracy getting monotonically WORSE as the weight rose,
# which is what a sign error produces. That null result is therefore not a
# measurement of this feature, and it should be re-run.
#
# That implied team total is then compared with what this team's games have
# typically been worth, and the ratio becomes a multiplier on volume.
#
# What this does NOT claim
# ------------------------
# Points are not yards, and the relationship between them is loose. A team
# projected for 31 in a shootout throws more than one projected for 17, but
# not proportionally more - some of the extra points come from field position
# and turnovers rather than volume. So the multiplier is shrunk toward 1 and
# clipped, the same treatment the defence factor gets, and the weight is a
# swept parameter rather than an assertion.

from typing import Optional

# League-average implied team total, used as the reference a game is compared
# against. ~22.5 points a side is a 45-point game, which is close to the
# long-run NFL average and stable enough not to need refitting each season.
#
# Deliberately a constant rather than a query: computing it per request would
# add a round trip to every projection, and the value moves by fractions of a
# point year to year.
LEAGUE_IMPLIED_TOTAL = 22.5


def implied_team_totals(total_line: Optional[float],
                        spread_line: Optional[float]) -> Optional[tuple]:
    """
    (home_implied, away_implied) from a posted total and spread.

    nflverse's spread_line is the HOME team's expected margin: POSITIVE when
    the home side is favoured, so +3 means the home team is expected to win by
    three. It "lines up with the result column" (home score minus away score).

    This was backwards until Sept 2026 - exactly the error this docstring used
    to warn about, and it did produce plausible-looking numbers. The test now
    anchors on nflverse's documented definition rather than on this code's own
    belief about it.

    Returns None when either line is missing, which is the normal state for a
    fixture the book has not priced yet.
    """
    if total_line is None or spread_line is None:
        return None
    if total_line <= 0:
        return None

    half = total_line / 2.0
    home = half + spread_line / 2.0
    away = half - spread_line / 2.0
    # A negative implied total is arithmetically possible with an absurd
    # spread and physically meaningless.
    if home < 0 or away < 0:
        return None
    return home, away


def environment_factor(implied_total: Optional[float], weight: float = 1.0,
                       clip=(0.85, 1.20), reference: float = LEAGUE_IMPLIED_TOTAL) -> float:
    """
    Multiplier for how much offence this game is expected to generate.

    A team implied for 28 in a 52-point game gets a number above 1; one
    implied for 16 gets a number below. Exactly average returns 1.0 and
    changes nothing.

    Shrunk toward 1 by `weight` and clipped, for the same reason the defence
    factor is: the relationship between implied points and player volume is
    real but loose. Some of a high total's extra points arrive through field
    position and short fields rather than extra plays, so scaling volume by
    the full points ratio would overstate it.

    The clip is asymmetric on purpose. Implied totals cluster between about 17
    and 30, so the downside is the more common extreme and the upside is
    rarer; letting a shootout push a projection up 20% is a bigger claim than
    letting a defensive game pull it down 15%.
    """
    if implied_total is None or implied_total <= 0 or not weight:
        return 1.0
    if reference <= 0:
        return 1.0

    raw = implied_total / reference
    shrunk = 1.0 + (raw - 1.0) * weight
    return max(clip[0], min(clip[1], shrunk))


def wind_factor(wind: Optional[float], roof: Optional[str],
                weight: float = 1.0, threshold: float = 15.0,
                per_mph: float = 0.008, floor: float = 0.88) -> float:
    """
    Suppression of passing volume in high wind.

    Indoors it is always 1.0 - a dome or closed roof has no wind, and the
    source leaves those rows with a stale or null value rather than zero, so
    reading the number without checking the roof would apply outdoor weather
    to an indoor game.

    Below the threshold this returns 1.0. Light wind does not measurably move
    passing numbers, and modelling it as if it did would add noise to every
    projection for the sake of the handful of genuinely windy games.

    Only ever reduces, never increases: there is no wind speed at which
    throwing gets easier.
    """
    if wind is None or not weight:
        return 1.0
    if (roof or "").lower() in ("dome", "closed"):
        return 1.0
    if wind <= threshold:
        return 1.0

    reduction = (wind - threshold) * per_mph * weight
    return max(floor, 1.0 - reduction)


# Which markets the environment multiplier should touch.
#
# Volume markets scale with how much offence a game produces. Efficiency
# markets do not: a quarterback's completion percentage is not higher in a
# shootout, he simply throws more. Applying the factor to a rate would be a
# category error, and the kind that still returns believable numbers.
ENVIRONMENT_SCALED = {
    "passing_yards", "passing_tds", "pass_attempts", "pass_completions",
    "rushing_yards", "rushing_tds", "rushing_attempts",
    "receiving_yards", "receiving_tds", "receptions", "targets",
    "field_goals_made", "field_goals_attempted", "extra_points_made",
}

# Markets where wind specifically matters. Rushing is, if anything, helped by
# a windy game because teams lean on it - but that is a game-script effect
# this doesn't try to model, so rushing is simply left alone.
WIND_SCALED = {
    "passing_yards", "passing_tds", "pass_attempts", "pass_completions",
    "receiving_yards", "receiving_tds", "receptions", "targets",
    "field_goals_made", "field_goals_attempted",
}


def scales_with_environment(stat_col: str) -> bool:
    return stat_col in ENVIRONMENT_SCALED


def scales_with_wind(stat_col: str) -> bool:
    return stat_col in WIND_SCALED
