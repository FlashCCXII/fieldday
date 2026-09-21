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
belongs to the worst k% of predictions? - and reads it against a plain normal,
which by construction has no outlier subpopulation at all.

What must hold:
  1. the NORMAL_SHARES benchmark really does describe a normal;
  2. a genuinely outlier-driven process separates from it by a clear margin;
  3. the verdict sentence tracks the arithmetic rather than being stale;
  4. share / mae_without are right on a case checkable by hand;
  5. degenerate inputs (empty, single row, all-equal, perfect fit) don't raise.

(1) matters most. The entire diagnostic is a comparison against those three
numbers - if they are wrong, every market misreads in the same direction and
nothing else in the output would reveal it. It has already earned its keep:
the 25% entry was first written as 50.8 from a rough reading of the algebra,
and the simulation below caught it (the true value is 51.60).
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
    concentration_verdict,
    error_concentration,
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
# 5. Degenerate inputs return rather than raise.
# ---------------------------------------------------------------------------
# Filtering to one player or one week is common, and a perfect fit is possible
# on a tiny sample. None of these should take the backtest down.

print("\n5. degenerate inputs")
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
