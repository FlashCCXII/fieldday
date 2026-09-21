"""
Error concentration: is the MAE made of ordinary misses or a few blowups?

Background: "the projections are accurate on most games, and the damage comes
from a handful of outlier games - severe weather, a late lineup change" is a
falsifiable claim about the SHAPE of the error distribution, and nothing in
the backtest answered it. MAE is an average and cannot tell many small errors
from a few huge ones; the tail table counts how MANY residuals are extreme but
not how much of the total error they own; kurtosis is symmetric and dominated
by the single largest sample.

So the diagnostic asks it directly - what share of the summed absolute error
belongs to the worst k% of predictions? - and reads it against a distribution
that by construction has no outlier subpopulation at all.

WHICH distribution is the whole game. The first version used a normal for
every market, and that is wrong in the direction that manufactures false
positives: a right-skewed market concentrates more than a normal with nothing
whatsoever wrong with it. On real RECEIVING_YARDS residuals (n=223, skew
+1.78, observed worst-5% share 18.0%):

    vs the normal null (14.65)  ->  +3.3   "slightly elevated, worth a look"
    vs the Gamma null   (19.5)  ->  -1.5   "on the null, if anything under it"

Same data, opposite conclusions. So the null is selected from the market's own
observed skew, and only falls back to the normal when residuals really are
symmetric.

What must hold:
  1. the symmetric benchmark really does describe a normal;
  2. a genuinely outlier-driven process separates from it by a clear margin;
  3. the verdict sentence tracks the arithmetic rather than being stale;
  4. share / mae_without are right on a case checkable by hand;
  5. the null tracks skew - each SKEW_TABLE row matches a real Gamma of that
     skew, the null rises monotonically, and the RECEIVING_YARDS case above
     lands on the correct side of zero;
  6. degenerate inputs (empty, single row, all-equal, perfect fit) don't raise.

(1) and (5) matter most: both are comparisons against stored constants, so if
a constant is wrong every market misreads in the same direction and nothing
else in the output would reveal it. Both have already earned their keep - the
worst-25% entry was first written as 50.8 from a rough reading of the algebra
(it is 51.60), and the skew-awareness in (5) exists because the normal-only
version gave the wrong verdict on the first real market it was pointed at.
"""
import math
import os
import random
import sys
import types

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

# The REAL function the backtest calls, not a re-implementation. It lives in
# its own module - rather than inline in backtest.py, which builds a database
# engine at import - precisely so this import works without a database.
from analysis.error_concentration import (  # noqa: E402
    NORMAL_SHARES,
    OUTLIER_THRESHOLD,
    SKEW_TABLE,
    concentration_verdict,
    error_concentration,
    null_shares,
)

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, f"{want} +/- {tol}"))


def truthy(name, got):
    (PASS if got else FAIL).append((name, got, "truthy"))


# ---------------------------------------------------------------------------
# 1. The benchmark constants describe an actual normal.
# ---------------------------------------------------------------------------
# Analytically, the worst k fraction of |z| lies beyond q = Phi^-1(1 - k/2),
# and carries 2*phi(q) of error against a total of E|z| = sqrt(2/pi). Checked
# here by SIMULATION instead, so a mistake in the algebra cannot pass by
# agreeing with itself.

print("1. NORMAL_SHARES against a simulated standard normal")
random.seed(20260921)
normal_sample = [random.gauss(0, 1) for _ in range(400_000)]
normal_conc = error_concentration(normal_sample)

for pct in sorted(NORMAL_SHARES):
    got = normal_conc[pct]["share"]
    want = NORMAL_SHARES[pct]
    print(f"   worst {pct:>5.0%}  simulated {got:5.2f}%   constant {want:5.2f}%")
    close(f"NORMAL_SHARES[{pct}] matches a real normal", got, want, 0.5)

# Scale invariance: concentration is a ratio, so receiving yards and
# receptions can be read against the same benchmark. If it were not, the
# benchmark would silently mean something different per market.
scaled = error_concentration([v * 137.0 for v in normal_sample[:20_000]])
base = error_concentration(normal_sample[:20_000])
for pct in (0.05, 0.10, 0.25):
    close("concentration is scale-invariant",
          scaled[pct]["share"], base[pct]["share"], 1e-9)


# ---------------------------------------------------------------------------
# 2. An outlier-driven process separates from the benchmark.
# ---------------------------------------------------------------------------
# The shape being tested for: a tight core (most games projected well) plus a
# rare, much wider component (weather, a lineup change, a blowout script).
# The diagnostic is only useful if the gap exceeds the sampling noise of a
# real market, which is a few hundred rows.

print("\n2. separation between an ordinary and an outlier-driven process")
random.seed(11)
outliery = [
    random.gauss(0, 0.6) if random.random() > 0.05 else random.gauss(0, 5.0)
    for _ in range(200_000)
]
outlier_conc = error_concentration(outliery)

n_share = normal_conc[0.05]["share"]
o_share = outlier_conc[0.05]["share"]
print(f"   worst 5% owns   normal {n_share:5.1f}%   outlier-driven {o_share:5.1f}%"
      f"   gap {o_share - n_share:5.1f} (threshold {OUTLIER_THRESHOLD})")
truthy("outlier-driven clears the threshold",
       o_share - n_share > OUTLIER_THRESHOLD)
truthy("and by an obvious margin, not a marginal one", o_share > 28)

# A distribution with no tail at all must concentrate LESS than a normal,
# confirming the benchmark sits between the regimes rather than at one end of
# the range - where it could only ever fire one way.
random.seed(5)
uniform = error_concentration([random.uniform(-1, 1) for _ in range(100_000)])
truthy("a no-tail distribution sits below the benchmark",
       uniform[0.05]["share"] < NORMAL_SHARES[0.05])


# ---------------------------------------------------------------------------
# 3. The verdict sentence tracks the arithmetic.
# ---------------------------------------------------------------------------
# This is the line actually read off the output, so it must not drift from the
# numbers above it.

print("\n3. verdict line")
truthy("a normal reads as 'no outlier subpopulation'",
       "no outlier subpopulation" in concentration_verdict(normal_conc))
truthy("a contaminated mixture reads as 'distinct failure mode'",
       "distinct failure mode" in concentration_verdict(outlier_conc))
check("no verdict when there is nothing to apportion",
      concentration_verdict({}), None)
check("no verdict on an empty sample",
      concentration_verdict(error_concentration([])), None)


# ---------------------------------------------------------------------------
# 4. Arithmetic on a hand-checkable case.
# ---------------------------------------------------------------------------
# Twenty errors: nineteen of 1.0 and one of 81.0, totalling 100.0. The worst
# 5% is exactly one row (20 * 0.05 = 1), owning 81.0/100.0. Removing it leaves
# nineteen 1.0s, so mae_without is exactly 1.0.

print("\n4. hand-checkable arithmetic")
hand = error_concentration([1.0] * 19 + [81.0])
close("worst 5% share", hand[0.05]["share"], 81.0, 1e-9)
close("MAE without the worst 5%", hand[0.05]["mae_without"], 1.0, 1e-9)
close("worst 10% share (81 + 1)", hand[0.10]["share"], 82.0, 1e-9)

# Magnitude, not bias: flipping every sign must change nothing. Otherwise the
# table would quietly read as a bias diagnostic instead.
a = error_concentration([5.0, -3.0, 2.0, -40.0] * 25)
b = error_concentration([-5.0, 3.0, -2.0, 40.0] * 25)
for pct in (0.05, 0.10, 0.25):
    close("sign does not affect concentration",
          a[pct]["share"], b[pct]["share"], 1e-9)

# Removing the LARGEST errors must lower the MAE. An inverted sort would make
# the headline shares wrong while still looking plausible.
random.seed(3)
errs = [random.gauss(0, 12) for _ in range(500)]
full_mae = sum(abs(e) for e in errs) / len(errs)
conc = error_concentration(errs)
for pct in (0.05, 0.10, 0.25):
    truthy("mae_without is below the full MAE",
           conc[pct]["mae_without"] < full_mae)

# With every error identical there is no concentration at all: the worst k%
# own exactly k%. This is the floor of the statistic, and confirms the share
# is normalised by count as well as by magnitude.
flat = error_concentration([4.0] * 1000)
close("all-equal errors: worst 5% own 5%", flat[0.05]["share"], 5.0, 1e-9)
close("all-equal errors: worst 25% own 25%", flat[0.25]["share"], 25.0, 1e-9)


# ---------------------------------------------------------------------------
# (moved to section 6)
# ---------------------------------------------------------------------------
# Filtering to one player or one week is common, and a perfect fit is possible
# on a tiny sample. None of these should take the backtest down.

# ---------------------------------------------------------------------------
# 5. The null tracks the market's skew.
# ---------------------------------------------------------------------------
# This is the correctness property that matters most in practice, because
# getting it wrong flips the verdict on real data rather than merely blurring
# it. A right-skewed distribution concentrates MORE than a normal with no
# outlier subpopulation present at all, so benchmarking a skewed market
# against a normal manufactures false positives.
#
# The case that motivated it, from real RECEIVING_YARDS residuals (n=223,
# observed skew +1.78, observed worst-5% share 18.0%):
#
#     vs the normal null (14.65)  ->  +3.3   "slightly elevated"
#     vs the Gamma null   (19.4)  ->  -1.4   "on the null"
#
# Same data, opposite conclusions.

print("\n5. the null tracks the market's skew")

# Each table row must match a real standardised Gamma of that skew - the rows
# are simulated constants, and nothing else would catch one being mistyped.
for skew in (0.5, 1.0, 1.75, 2.5):
    random.seed(900 + int(skew * 100))
    k = (2.0 / skew) ** 2
    raw = [random.gammavariate(k, 1.0) for _ in range(120_000)]
    mu = sum(raw) / len(raw)
    sd = (sum((v - mu) ** 2 for v in raw) / len(raw)) ** 0.5
    got = error_concentration([(v - mu) / sd for v in raw], skew=skew)
    want = null_shares(skew)
    print(f"   skew {skew:.2f}  worst 5%: simulated {got[0.05]['share']:5.2f}%"
          f"   table {want[0.05]:5.2f}%")
    close(f"SKEW_TABLE[{skew}] matches a real Gamma of that skew",
          got[0.05]["share"], want[0.05], 0.6)

# The null must RISE with skew, or the correction runs the wrong way and makes
# the false-positive problem worse rather than better.
rising = [null_shares(s)[0.05] for s in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0)]
truthy("the worst-5% null rises monotonically with skew",
       all(a < b for a, b in zip(rising, rising[1:])))
print(f"   worst-5% null across skew 0 -> 3: "
      f"{' -> '.join(f'{v:.1f}' for v in rising)}")

# Interpolation between rows, and clamping outside them.
mid = null_shares(0.875)[0.05]
truthy("interpolates between table rows",
       SKEW_TABLE[0.75][0] < mid < SKEW_TABLE[1.00][0])
check("clamps above the table rather than extrapolating",
      null_shares(9.0)[0.05], SKEW_TABLE[3.00][0])
check("sign-blind: left skew uses the same null as right",
      null_shares(-1.75)[0.05], null_shares(1.75)[0.05])
check("NaN skew falls back to the symmetric null",
      null_shares(float("nan"))[0.05], NORMAL_SHARES[0.05])
check("skew 0 is exactly the normal", null_shares(0.0), NORMAL_SHARES)

# The regression this whole section exists to prevent: the real measurement.
observed_share = 18.0
truthy("real RECEIVING_YARDS reads as elevated against a NORMAL null",
       observed_share - null_shares(0.0)[0.05] > 3.0)
truthy("...but as on-the-null against its OWN skew - the correct answer",
       observed_share - null_shares(1.78)[0.05] < 0)
print(f"   observed 18.0%   vs normal null {null_shares(0.0)[0.05]:.1f}%"
      f"  ({observed_share - null_shares(0.0)[0.05]:+.1f})"
      f"   vs skew-1.78 null {null_shares(1.78)[0.05]:.1f}%"
      f"  ({observed_share - null_shares(1.78)[0.05]:+.1f})")

# And the verdict must name which null it used, so the reader can tell.
skewed_conc = error_concentration(errs, skew=1.78)
truthy("the verdict names the Gamma null when the market is skewed",
       "Gamma" in concentration_verdict(skewed_conc))
truthy("and does not claim 'Gamma' for a symmetric market",
       "Gamma" not in concentration_verdict(error_concentration(errs, skew=0.0)))


# ---------------------------------------------------------------------------
# 6. Degenerate inputs return rather than raise.
# ---------------------------------------------------------------------------
print("\n6. degenerate inputs")
check("empty input returns {}", error_concentration([]), {})
check("all-zero errors return {} (nothing to apportion)",
      error_concentration([0.0] * 50), {})
single = error_concentration([7.0])
close("a single row owns 100% of the error", single[0.05]["share"], 100.0, 1e-9)
check("and leaves a zero MAE behind it", single[0.05]["mae_without"], 0.0)
truthy("NaN-free on a realistic sample",
       all(not math.isnan(v["share"]) for v in conc.values()))


print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
