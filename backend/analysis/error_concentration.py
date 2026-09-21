"""
Error concentration: is the MAE made of many ordinary misses, or a few blowups?

WHY THIS IS A SEPARATE MODULE

The obvious home for this is backtest.py, next to the other residual
diagnostics. It lives here instead because backtest.py imports
`database.db_updater` at module scope, which builds a SQLAlchemy engine on
import - so nothing in that file can be unit-tested without a database. Put
this function there and the only way to test it is to re-implement it in the
test, which tests the copy rather than the code. That failure mode has already
bitten this project once (a seeder change verified by grep, which passed 417
tests while being broken), so the arithmetic lives somewhere importable.


WHAT IT MEASURES

"The projections are accurate on most games; the damage comes from a handful
of outlier games" is a falsifiable claim about the SHAPE of the error
distribution, and none of the existing diagnostics answer it:

  * MAE is an average - it cannot tell many small errors from a few huge ones.
  * The tail table counts HOW MANY residuals are extreme, not how much of the
    total error they own.
  * Kurtosis is symmetric and dominated by the single largest sample.

So: what share of the summed absolute error belongs to the worst k% of
predictions?


THE NULL HAS TO MATCH THE MARKET'S SKEW

The first version of this benchmarked everything against a normal. That is
wrong, and wrong in a way that manufactures false positives.

A right-skewed distribution concentrates MORE than a normal with no outlier
subpopulation present at all - the skew itself puts more of the total error
in the top slice. Receiving yards has residual skew around +1.8, and at that
skew a pure Gamma - the exact family the engine fits, behaving perfectly -
already owns 19.4% of its error in the worst 5%, against a normal's 14.7%.

Measured on real RECEIVING_YARDS residuals (n=223): observed 18.0%.

    vs the normal null:   +3.3   "slightly elevated, maybe something there"
    vs the Gamma null:    -1.4   "on the null, and if anything under it"

Same data, opposite conclusions. Benchmarking a skewed market against a normal
would have sent someone hunting a failure mode that is not there. So the null
is chosen from the market's OWN observed skew, and falls back to the normal
only when the residuals really are symmetric.


HOW TO READ IT

  near the null        the error is spread across ordinary games. There is no
                       outlier subpopulation to go and model, and the residual
                       MAE is the week-to-week variance of the sport. Widening
                       intervals is the only honest response.

  well above it        there IS a distinct failure mode. The games in the top
                       slice can be pulled out and inspected for a common
                       cause (weather, injury, blowout script), and that cause
                       is worth a feature.

`mae_without` is the ceiling on the second case: what MAE would be if the
worst k% vanished entirely. It is deliberately optimistic - it assumes those
games are perfectly identifiable IN ADVANCE, which they are not - so it bounds
the prize rather than estimating it.
"""

# Share of total absolute error owned by the worst 5 / 10 / 25%, as a function
# of the distribution's skew.
#
# skew 0.00 is a standard normal, and those three entries are analytic. The
# worst k fraction of |z| lies beyond q = Phi^-1(1 - k/2); since the integral
# of z*phi(z) from q to infinity is phi(q), both tails carry 2*phi(q) against
# a total of E|z| = sqrt(2/pi) = 0.79788:
#
#     k=0.05  q=1.9600  ->  2(0.05844)/0.79788 = 14.65%
#     k=0.10  q=1.6449  ->  2(0.10314)/0.79788 = 25.85%
#     k=0.25  q=1.1503  ->  2(0.20594)/0.79788 = 51.60%
#
# Every other row is a standardised Gamma with shape k = (2/skew)^2, simulated
# at n=300,000. Gamma because that is the family the projection engine
# actually fits, so the null is "the model is behaving exactly as designed"
# rather than an unrelated textbook shape.
#
# Note the worst-25% column is nearly flat in skew (51.4 - 52.7 across the
# whole range) while the worst-5% column nearly doubles (14.7 -> 24.4). The
# verdict reads the 5% column, which is precisely the one where getting the
# null wrong matters most.
#
# The normal row is confirmed against simulation in
# tests/test_error_concentration.py rather than by re-deriving the algebra
# there - an algebra error cannot pass by agreeing with itself. That test
# earned its keep immediately: the 25% entry was first written as 50.8 from a
# rough reading, and the simulation caught it.
SKEW_TABLE = {
    # skew: (worst 5%, worst 10%, worst 25%)
    0.00: (14.65, 25.85, 51.60),
    0.25: (14.74, 25.90, 51.54),
    0.50: (15.10, 26.11, 51.50),
    0.75: (15.72, 26.53, 51.50),
    1.00: (16.54, 27.14, 51.48),
    1.25: (17.56, 28.01, 51.51),
    1.50: (18.42, 28.98, 51.42),
    1.75: (19.41, 30.18, 51.50),
    2.00: (20.29, 31.25, 51.54),
    2.50: (22.44, 33.64, 52.03),
    3.00: (24.43, 35.87, 52.72),
}

_PERCENTILES = (0.05, 0.10, 0.25)

# Kept as the symmetric special case, for callers that have no skew estimate.
NORMAL_SHARES = dict(zip(_PERCENTILES, SKEW_TABLE[0.00]))

# How far above the null the worst 5% must sit before calling it a real
# failure mode. A normal and a 5%-contaminated mixture are separated by ~18
# points, so 8 sits well between them with room for the sampling noise of a
# few-hundred-row market.
OUTLIER_THRESHOLD = 8.0


def null_shares(skew=0.0):
    """
    Expected concentration for a well-behaved distribution of this skew.

    Linearly interpolated between table rows. Skew is taken as |skew| - a
    left-skewed market concentrates its error the same way a right-skewed one
    does, just on the other side, and this statistic is sign-blind by design.
    Clamped to the table's range rather than extrapolated: past skew 3 the
    Gamma's own tail behaviour stops being a sensible null for a box-score
    market anyway.
    """
    s = abs(skew) if skew is not None and skew == skew else 0.0  # NaN -> 0
    keys = sorted(SKEW_TABLE)
    s = min(max(s, keys[0]), keys[-1])

    lo = max(k for k in keys if k <= s)
    hi = min(k for k in keys if k >= s)
    if lo == hi:
        vals = SKEW_TABLE[lo]
    else:
        t = (s - lo) / (hi - lo)
        vals = tuple(a + t * (b - a) for a, b in zip(SKEW_TABLE[lo], SKEW_TABLE[hi]))
    return dict(zip(_PERCENTILES, vals))


def error_concentration(errors, skew=0.0):
    """
    Args:
        errors: signed errors in real units (yards, receptions). Sign is
            ignored - this is a magnitude statistic, not a bias one.
        skew: the market's observed residual skew, which selects the null.
            Defaults to 0 (normal). Pass the measured value for any market
            the engine models with a skewed family, or the null will be too
            low and ordinary behaviour will read as a failure mode.

    Returns:
        {pct: {"share", "normal", "null_skew", "mae_without"}}, or {} if there
        is no error to apportion (empty input, or a perfect fit).

        "normal" is the null for THIS skew - the name is kept for the column
        header it feeds, which reads "an ordinary spread".
    """
    abs_errors = sorted((abs(e) for e in errors), reverse=True)
    total = sum(abs_errors)
    if not abs_errors or total <= 0:
        return {}

    nulls = null_shares(skew)
    out = {}
    for pct in _PERCENTILES:
        # At least one row, so a small sample still reports something rather
        # than dividing by zero. Filtering to a single player or week is
        # common and should not raise.
        k = max(1, int(len(abs_errors) * pct))
        remaining = len(abs_errors) - k
        out[pct] = {
            "share": sum(abs_errors[:k]) / total * 100,
            "normal": nulls[pct],
            "null_skew": abs(skew) if skew == skew else 0.0,
            "mae_without": (sum(abs_errors[k:]) / remaining) if remaining else 0.0,
        }
    return out


def concentration_verdict(concentration):
    """
    One line saying which of the two regimes the numbers fall in, or None if
    the worst-5% slice was not computed.
    """
    top = concentration.get(0.05)
    if not top or top.get("normal") is None:
        return None

    skew = top.get("null_skew") or 0.0
    against = (f"a Gamma of the same skew ({skew:.1f})" if skew >= 0.25
               else "an ordinary symmetric spread")

    if top["share"] - top["normal"] > OUTLIER_THRESHOLD:
        return ("the worst 5% own far more of the error than " + against +
                " would give them. There IS a distinct failure mode here - "
                "pull those games and look at them.")
    return ("in line with " + against + ". The error is NOT concentrated in "
            "a few blown-up games; it is spread across normal ones, and there "
            "is no outlier subpopulation to go and model.")
