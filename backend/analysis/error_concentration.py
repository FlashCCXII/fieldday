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


HOW TO READ IT

The benchmark is a plain normal, which has no outlier subpopulation at all by
construction - it is what "no outlier problem" numerically looks like:

    worst  5%  ->  14.7% of total error
    worst 10%  ->  25.9%
    worst 25%  ->  51.6%

A genuinely outlier-driven process - tight core plus rare wide component -
runs near 32% / 42% / 63% instead.

  near the benchmark   the error is spread across ordinary games. There is no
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

# Share of total absolute error owned by the worst k% of a standard normal.
#
# For a standard normal the worst k fraction by |z| are those beyond
# q = Phi^-1(1 - k/2). Since the integral of z*phi(z) from q to infinity is
# phi(q), the error they carry is 2*phi(q) counting both tails, and the share
# is 2*phi(q) / E|z| with E|z| = sqrt(2/pi) = 0.79788:
#
#     k=0.05  q=1.9600  ->  2(0.05844)/0.79788 = 14.65%
#     k=0.10  q=1.6449  ->  2(0.10314)/0.79788 = 25.85%
#     k=0.25  q=1.1503  ->  2(0.20594)/0.79788 = 51.60%
#
# Confirmed by simulation in tests/test_error_concentration.py rather than by
# re-deriving the algebra there - an algebra error cannot pass by agreeing
# with itself. That test earned its keep immediately: the 25% entry was
# first written as 50.8 from a rough reading, and the simulation caught it.
#
# These three numbers are the yardstick the whole diagnostic is read against;
# if they are wrong every market misreads in the same direction and nothing
# else in the output would show it.
NORMAL_SHARES = {0.05: 14.65, 0.10: 25.85, 0.25: 51.60}

# How far above the normal benchmark the worst 5% must sit before calling it a
# real failure mode. Chosen because a normal and a 5%-contaminated mixture are
# separated by ~17 points, so 8 sits between them with room for the sampling
# noise of a few-hundred-row market.
OUTLIER_THRESHOLD = 8.0


def error_concentration(errors, percentiles=(0.05, 0.10, 0.25)):
    """
    Args:
        errors: signed errors in real units (yards, receptions). Sign is
            ignored - this is a magnitude statistic, not a bias one.

    Returns:
        {pct: {"share", "normal", "mae_without"}}, or {} if there is no error
        to apportion (empty input, or a perfect fit).
    """
    abs_errors = sorted((abs(e) for e in errors), reverse=True)
    total = sum(abs_errors)
    if not abs_errors or total <= 0:
        return {}

    out = {}
    for pct in percentiles:
        # At least one row, so a small sample still reports something rather
        # than dividing by zero. Filtering to a single player or week is
        # common and should not raise.
        k = max(1, int(len(abs_errors) * pct))
        remaining = len(abs_errors) - k
        out[pct] = {
            "share": sum(abs_errors[:k]) / total * 100,
            "normal": NORMAL_SHARES.get(pct),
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
    if top["share"] - top["normal"] > OUTLIER_THRESHOLD:
        return ("the worst 5% own far more of the error than an ordinary "
                "spread would give them. There IS a distinct failure mode "
                "here - pull those games and look at them.")
    return ("close to an ordinary spread. The error is NOT concentrated in a "
            "few blown-up games; it is spread across normal ones, and there "
            "is no outlier subpopulation to go and model.")
