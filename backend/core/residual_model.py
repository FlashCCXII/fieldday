# backend/core/residual_model.py
#
# Per-market empirical distribution of standardised residuals.
#
# Why this exists
# ---------------
# Every probability this app quotes came from a Gamma moment-matched to the
# projection's mean and sd. Backtesting says that family is right in three
# moments and wrong in the fourth, for at least one market:
#
#   RECEIVING_YARDS   n=470   sd(z)=0.981   skew=+2.20   kurtosis=14.23
#                             the fitted Gamma's own skew is 2.13  (matches)
#                             its kurtosis is             9.80  (4.4 too thin)
#
# The consequence is concentrated exactly where a "best bet" ranking looks:
# the 80-90% bucket hit 73.2% and the 90-100% bucket hit 87.6%.
#
# Four explanations were tested and rejected before landing here - busts
# (RECEPTIONS is clean at +0.1), a compound catches x yards-per-catch
# structure (simulated -2.1 against an observed -11.8), an undersized sd
# (sd(z) is 0.981, and inflating to 1.50 made calibration worse), and pooling
# players of different volatility (adds 0.7 of the 4.4 gap). What is left is
# genuinely fatter tails than a Gamma has.
#
# Rather than guess at a fifth parametric family, this reads the distribution
# off the data. `z = (actual - projected) / sd` is measured by the backtest,
# its quantiles are stored per market, and probabilities are looked up from
# that curve. No family to pick, per market or ever again - a new market that
# behaves oddly gets its own measured shape rather than an argument about
# which textbook distribution suits it.
#
# Falls back to the Gamma whenever a market has no fit, so an unfitted market
# behaves exactly as it does today.

import bisect
import json
import os
from typing import Dict, List, Optional

# Written by analysis/fit_residuals.py, read here. A plain data file rather
# than code so refitting is a data change and shows up as one in review.
FIT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "residual_fits.json")

# Below this many samples a market's own empirical curve is noisier than the
# Gamma it would replace, so the Gamma is kept. 200 is a judgement call: the
# fitted markets have 300-470 and the tail quantiles there rest on a few dozen
# points each, which is thin but usable.
MIN_SAMPLES = 200


class ResidualFit:
    """
    One market's measured residual distribution, as a quantile curve.

    `quantiles` are the sorted z values at evenly spaced probabilities from
    0 to 1 inclusive, so index i corresponds to p = i / (len - 1).
    """

    def __init__(self, market: str, quantiles: List[float], n: int,
                 sd: float, skew: float, kurtosis: float):
        self.market = market
        self.quantiles = quantiles
        self.n = n
        self.sd = sd
        self.skew = skew
        self.kurtosis = kurtosis

    def p_above(self, z: float) -> float:
        """
        P(Z > z) read off the measured curve, linearly interpolated.

        Beyond the measured range this returns 0 or 1 rather than
        extrapolating. That is a real limitation and the honest one: a curve
        built from 470 games has nothing to say about a 1-in-10,000 outcome,
        and inventing a tail shape there would put us back to guessing at a
        family. Callers that need a strict (0, 1) bound should clamp.
        """
        qs = self.quantiles
        if not qs:
            return 0.5
        if z <= qs[0]:
            return 1.0
        if z >= qs[-1]:
            return 0.0

        i = bisect.bisect_right(qs, z)
        lo, hi = qs[i - 1], qs[i]
        step = 1.0 / (len(qs) - 1)
        # Fraction of the way between the two bracketing quantiles.
        frac = 0.0 if hi == lo else (z - lo) / (hi - lo)
        p_below = (i - 1) * step + frac * step
        return 1.0 - p_below


_FITS: Optional[Dict[str, ResidualFit]] = None


def _load() -> Dict[str, ResidualFit]:
    global _FITS
    if _FITS is not None:
        return _FITS

    fits: Dict[str, ResidualFit] = {}
    try:
        with open(FIT_PATH) as fh:
            raw = json.load(fh)
        for market, entry in (raw.get("markets") or {}).items():
            if entry.get("n", 0) < MIN_SAMPLES:
                continue
            quantiles = entry.get("quantiles") or []
            if len(quantiles) < 3:
                continue
            fits[market.upper()] = ResidualFit(
                market=market.upper(),
                quantiles=quantiles,
                n=entry["n"],
                sd=entry.get("sd", 1.0),
                skew=entry.get("skew", 0.0),
                kurtosis=entry.get("kurtosis", 3.0),
            )
    except FileNotFoundError:
        # Expected before the first fit is run. The Gamma remains in use.
        pass
    except (ValueError, KeyError, TypeError) as exc:
        # A malformed fit file must not take the API down, and must not
        # silently change every probability either. Say so and fall back.
        print(f"⚠️  residual fits at {FIT_PATH} could not be read ({exc}); "
              "falling back to the Gamma.")

    _FITS = fits
    return _FITS


def fit_for(market: Optional[str]) -> Optional[ResidualFit]:
    if not market:
        return None
    return _load().get(market.upper())


def reset_cache() -> None:
    """Drop the cached fits, so a refit is picked up without a restart."""
    global _FITS
    _FITS = None
