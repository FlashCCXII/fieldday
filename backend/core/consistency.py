"""
Consistency rating: how steady a player's line is for this market, as
High / Medium / Low.

What it is built on
-------------------
The model's own predictive sd - the number that already sets the probability
and the range. So consistency is NOT a new input: at the same projected mean a
volatile player already gets a wider range and probabilities nearer 50%. The
rating makes that visible, so "70% over" next to Low reads differently from
70% next to High. (Decision, Oct 2026: informational on top of a probability
that already accounts for it - feeding it in a second time would count the
volatility twice.)

    cv = sd / projected        (coefficient of variation)

lower cv = steadier. cv only means something WITHIN a market (receiving
yards run ~0.8, NBA points ~0.3), so the cut points are per league+market.

Why the cut points start EMPTY
------------------------------
The backtest found the sd does not separate steady from volatile players as
cleanly as its raw numbers suggest: sd(z) was 0.91 for low-cv players and
0.74 for high-cv ones (RECEIVING_YARDS, n=541) - the stated spread of
volatile players is overstated relative to steady ones. A badge built on that
without checking would claim more than the numbers support.

So a market gets a rating only after analysis/consistency_check.py has shown,
on held-out games, that the tiers it defines actually differ in how far
results land from the projection (High < Medium < Low, with the High/Low gap
significant). That script prints the CUTOFFS entry to paste here. No entry ->
no rating -> no badge.
"""
from typing import Optional

# league -> market -> (max cv for "high", max cv for "medium"). Above -> "low".
# Only markets that PASSED analysis/consistency_check.py belong here.
#
# Run 1 Oct 2026 (NFL 2,179 samples, NBA 2,957; tiers set on one half, scored
# on the other). Every market tested passed: realized spread rose High ->
# Medium -> Low, P(Low > High) = 1.000 in all seven. E.g. receiving yards
# 0.517 / 0.628 / 0.814, NBA points 0.302 / 0.455 / 0.707.
#
# What the same run says about the PROBABILITY (sd(z) per tier, 1 = right):
#   NFL  receiving 1.01 / 0.91 / 0.74, rushing 1.11 / 0.99 / 0.70,
#        passing 1.04 / 0.78 / 0.73 - the volatile tier's spread is
#        overstated, so its probabilities sit a little too close to 50%.
#        The ranking holds; the size of the gap is exaggerated.
#   NBA  0.88-1.10 across tiers - calibrated.
# Markets not listed (TDs, threes, kicking...) weren't tested: no badge.
CUTOFFS: dict = {
    "nfl": {"RECEIVING_YARDS": (0.902, 1.259), "RUSHING_YARDS": (0.871, 1.434),
            "PASSING_YARDS": (0.383, 0.538), "RECEPTIONS": (0.833, 1.118)},
    "nba": {"PTS": (0.54, 0.765), "REB": (0.604, 0.785), "AST": (0.773, 1.07)},
}

LABELS = {"high": "High consistency", "medium": "Medium consistency", "low": "Low consistency"}


def rate(league: str, market: str, projected, sd) -> Optional[dict]:
    cuts = CUTOFFS.get((league or "").lower(), {}).get((market or "").upper())
    if not cuts or not projected or not sd or projected <= 0 or sd <= 0:
        return None
    cv = float(sd) / float(projected)
    level = "high" if cv <= cuts[0] else "medium" if cv <= cuts[1] else "low"
    return {"level": level, "label": LABELS[level], "cv": round(cv, 3)}
