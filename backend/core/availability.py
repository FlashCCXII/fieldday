"""
Turning an injury designation into a projection adjustment.

STATUS: the FILTER ships, the MULTIPLIER does not.

    is_unavailable()      IN USE. Out/Doubtful players are excluded from Top
                          Picks and flagged in the UI. Not a statistical
                          inference - across 2022-2025, 4,572 `Out`
                          designations produced ZERO box-score lines.

    availability_factor() MEASURED AND NOT SHIPPED. w_availability is 0.0,
                          the identity. It failed its out-of-sample test:

                              fit  2022-23   0.867 [0.801, 0.934]
                              test 2024-25   0.958 [0.878, 1.038]

                          The test CI includes 1.0. The pooled 3.56 sigma
                          below was one half of the sample carrying the
                          other. Kept here, wired and tested, because the
                          mechanism is sound and one post-hoc result (see
                          the end of this docstring) suggests where to look
                          next.

The rest of this file documents the original measurement, which is still the
best description of what was found - it just did not replicate.


MEASURED BEFORE BUILT

This is the first model input in six attempts that survived its own probe, and
it only got built because the raw effect was measured first
(analysis/probe_injuries.py, seasons 2022-2025, no model involved - each
flagged player-week compared against that player's own mean over his other
games that season):

    designation      market       n     actual / own mean
    Questionable     receiving   772    0.908 +/- 0.031    3.0 sigma
    Questionable     rushing     261    0.904 +/- 0.049    1.9 sigma
    Questionable     passing      56    1.091 +/- 0.131    0.7 sigma
    ----------------------------------------------------------------
    COMBINED (receiving + rushing, inverse-variance weighted)
                                1033    0.907 +/- 0.026    3.56 sigma

Receiving and rushing are independent samples of the same quantity and agree
to within 0.004, which is what makes the combined figure credible rather than
a single marginal result.


WHY THIS IS NOT VALIDATED BY POOLED MAE

It cannot be, and that was worth establishing before running a sweep that
would have come back empty.

Designations cover 4.1% of player-game rows. Removing a bias b from residuals
of sd sigma lowers MAE by roughly b^2 / (sigma * sqrt(2pi)); at a 9.3% effect
on a ~45-yard player that is 0.28 yards on the flagged rows and 0.011 yards
pooled. The six changes already dismissed as noise moved pooled MAE by 0.02 to
0.28. This one is 9x smaller than the smallest of those, so a paired bootstrap
on pooled MAE would return nothing regardless of whether the adjustment is
right.

That is a statement about the metric, not the effect. Where it does bite is
bet selection, because Top Picks ranks on P(over) and a 9.3% inflated mean
moves that by 8-10 points near the line:

    proj 70, line 66.5   shown 55.0%   true 45.7%
    proj 55, line 52.2   shown 54.6%   true 46.1%

That is the difference between a bet worth making and one that is not. So the
validation is out-of-sample stability of the RATIO on flagged rows (fit on
2022-23, test on 2024-25) plus bias on the flagged subset - not pooled MAE.


WHAT THE OUT-OF-SAMPLE TEST LEFT BEHIND

One result did survive the split, and it is the reason this code stays wired
rather than being deleted. Bias on flagged rows improved in BOTH test seasons
when corrected by 0.907:

    receiving   +2.77  ->  -0.82 yards
    rushing     +4.43  ->  +0.38 yards

That bias is base-weighted while the ratio above is not, so the two can only
disagree if the suppression is concentrated in HIGH-BASELINE players - a WR1
averaging 90 yards losing more than a WR4 averaging 20. A factor that scales
with projection size could be real where a flat one is not.

That is a hypothesis generated from data already looked at, which is exactly
how the last six false positives started. It needs its own pre-registered
out-of-sample test before any weight moves off zero.


PASSING IS DELIBERATELY EXCLUDED

n=56, ratio 1.091, and pointing the wrong way. A quarterback carrying a
Questionable tag who still starts is a different situation from a receiver in
the same position - teams do not start a compromised QB the way they will
play a banged-up WR3 - and there is no sample here to model it with. Applying
the receiving/rushing factor to passing would be extending a measurement past
the data that produced it.
"""

# Designations that mean the player is not expected to play.
#
# Measured: across 2022-2025, 4,572 `Out` rows produced ZERO box-score lines.
# Doubtful is grouped with them on the same reasoning - it is the tier above
# Out - though it is rare enough (612 rows, 1 with a stat) that the grouping
# barely matters either way.
UNAVAILABLE_STATUSES = frozenset({"Out", "Doubtful"})

# Designations that mean reduced production, conditional on playing.
DIMINISHED_STATUSES = frozenset({"Questionable"})

# The measured factor. One number, not per-market, because receiving and
# rushing agreed to within 0.004 and splitting them would be fitting noise.
QUESTIONABLE_FACTOR = 0.907

# Markets the factor is applied to. Passing is absent on purpose - see above.
# Composite markets inherit through their component stats rather than being
# listed, so a rush+rec line is adjusted once via its parts.
DIMINISHED_MARKETS = frozenset({
    "RECEIVING_YARDS", "RECEPTIONS", "TARGETS", "RECEIVING_TDS",
    "RUSHING_YARDS", "RUSHING_ATTEMPTS", "RUSHING_TDS",
    "ANYTIME_TD",
})


def is_unavailable(status):
    """True when the designation means the player is not expected to play."""
    return bool(status) and status.strip() in UNAVAILABLE_STATUSES


def availability_factor(status, market, weight=1.0):
    """
    Multiplier for a projected mean, given a pre-game designation.

    Args:
        status: report_status from the injury feed, or None. NULL is the
            common case (53% of feed rows) and means "on the report with no
            game-status designation" - which is NOT the same as injured, and
            gets the identity.
        market: the stat being projected. Markets outside DIMINISHED_MARKETS
            are returned unchanged rather than assumed similar.
        weight: sweep parameter. 0.0 is EXACTLY the identity, so the
            backtest's baseline is bit-identical to not having this feature
            at all; 1.0 applies the measured factor in full. Intermediate
            values interpolate, which is what the sweep walks.

    Returns:
        A float multiplier. Never returns 0 for an unavailable player - that
        is an availability decision, made by the caller via is_unavailable(),
        not something to smuggle in as a multiply-by-zero.
    """
    if not status or not market:
        return 1.0
    if market not in DIMINISHED_MARKETS:
        return 1.0
    if status.strip() not in DIMINISHED_STATUSES:
        return 1.0
    # Linear in the weight so that weight=0 is the identity exactly, with no
    # floating-point residue. (1 - w) + w*f, not f**w.
    return 1.0 + weight * (QUESTIONABLE_FACTOR - 1.0)
