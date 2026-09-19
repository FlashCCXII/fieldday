"""
Empirical residual distributions.

Background: the Gamma used for every probability is right in mean, variance
and skew, and too thin in the tails for at least one market.

    RECEIVING_YARDS  n=470  sd(z)=0.981  skew=+2.20  kurtosis=14.23
                            the fitted Gamma implies skew 2.13, kurtosis 9.80

That lands in the 80-100% buckets (stated 85% hit 73.2%), which is exactly
where an edge ranking looks. Rather than pick another family, the shape is
measured and read off a quantile curve.

What must hold:
  1. a market WITHOUT a fit is unchanged - this is additive, not a rewrite;
  2. a market WITH a fit reproduces its own distribution;
  3. a corrupt or missing fit file falls back rather than crashing;
  4. probabilities stay inside (0, 1) even past the measured range.
"""
import json
import math
import os
import random
import statistics
import sys
import tempfile
import types

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from core import residual_model  # noqa: E402
from core.projection_math import over_probability  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, f"{want} +/- {tol}"))


def quantiles_of(values, count=101):
    ordered = sorted(values)
    out = []
    for i in range(count):
        pos = i / (count - 1) * (len(ordered) - 1)
        lo = int(pos)
        hi = min(lo + 1, len(ordered) - 1)
        frac = pos - lo
        out.append(ordered[lo] * (1 - frac) + ordered[hi] * frac)
    return out


def write_fit(path, market, zs):
    with open(path, "w") as fh:
        json.dump({"generated": "test", "revision": "test", "markets": {
            market: {"n": len(zs), "mean": 0.0, "sd": 1.0, "skew": 0.0,
                     "kurtosis": 3.0, "quantiles": quantiles_of(zs)}}}, fh)
    residual_model.FIT_PATH = path
    residual_model.reset_cache()


# --- A market whose residuals are deliberately fatter-tailed than a Gamma ---
random.seed(4)
K = 0.88   # the shape the receiving-yards moments imply
RAW = []
for _ in range(60000):
    g = random.gammavariate(K, 1.0)
    z = (g - K) / math.sqrt(K)
    if random.random() < 0.06:
        z *= 2.3
    RAW.append(z)
_m, _s = statistics.mean(RAW), statistics.pstdev(RAW)
ZS = [(v - _m) / _s for v in RAW]

kurt = sum(v ** 4 for v in ZS) / len(ZS)
print(f"--- synthetic market: kurtosis {kurt:.1f} (a Gamma at k={K} gives "
      f"{3 + 6 / K:.1f}) ---")

tmpdir = tempfile.mkdtemp()
fit_path = os.path.join(tmpdir, "residual_fits.json")
original_path = residual_model.FIT_PATH


# === 1. No fit -> unchanged =================================================
print("--- a market with no fit is untouched ---")
write_fit(fit_path, "RECEIVING_YARDS", ZS)

MEAN, SD = 26.2, 27.9
for line in (20.0, 40.0, 60.0):
    plain = over_probability(MEAN, SD, line, skewed=True)
    unfitted = over_probability(MEAN, SD, line, skewed=True, market="RUSHING_YARDS")
    check(f"unfitted market identical at line {line:g}", plain, unfitted)
# Passing no market at all must also be the old behaviour.
check("no market argument is the old behaviour",
      over_probability(MEAN, SD, 40.0, skewed=True),
      over_probability(MEAN, SD, 40.0, skewed=True, market=None))


# === 2. A fitted market reproduces its own distribution =====================
print("--- a fitted market matches its measured shape ---")
for off in (-0.5, 0.0, 0.5, 1.0, 1.5):
    line = MEAN + off * SD
    if line <= 0:
        continue
    empirical = over_probability(MEAN, SD, line, skewed=True,
                                 market="RECEIVING_YARDS") * 100
    truth = sum(1 for z in ZS if MEAN + z * SD > line) / len(ZS) * 100
    close(f"empirical matches truth at proj{off:+.1f}sd", empirical, truth, 1.0)

# And it should be CLOSER to truth than the Gamma at the tail that motivated
# all this - otherwise the change earns nothing.
line = MEAN + 1.5 * SD
truth = sum(1 for z in ZS if MEAN + z * SD > line) / len(ZS) * 100
gamma_err = abs(over_probability(MEAN, SD, line, skewed=True) * 100 - truth)
emp_err = abs(over_probability(MEAN, SD, line, skewed=True,
                               market="RECEIVING_YARDS") * 100 - truth)
check("empirical beats the Gamma in the tail", emp_err < gamma_err, True)
print(f"    at proj+1.5sd: Gamma off by {gamma_err:.2f}, empirical by {emp_err:.2f}")

# Case-insensitive, since callers pass whatever the prop key happens to be.
check("market lookup is case-insensitive",
      over_probability(MEAN, SD, 40.0, skewed=True, market="receiving_yards"),
      over_probability(MEAN, SD, 40.0, skewed=True, market="RECEIVING_YARDS"))


# === 3. Probabilities stay inside (0, 1) ====================================
print("--- past the measured range ---")
# The curve knows nothing beyond its own extremes and returns a hard 0 or 1
# there. Quoting 0% or 100% to a user would be a stronger claim than 470 games
# can support, so the caller clamps.
for line in (-500.0, 5000.0):
    p = over_probability(MEAN, SD, line, skewed=True, market="RECEIVING_YARDS")
    check(f"strictly inside (0,1) at line {line:g}", 0.0 < p < 1.0, True)
check("a far line below is near-certain",
      over_probability(MEAN, SD, -500.0, skewed=True, market="RECEIVING_YARDS") > 0.99,
      True)
check("a far line above is near-impossible",
      over_probability(MEAN, SD, 5000.0, skewed=True, market="RECEIVING_YARDS") < 0.01,
      True)


# === 4. Bad inputs fall back instead of failing =============================
print("--- corrupt and missing fit files ---")
bad = os.path.join(tmpdir, "bad.json")
with open(bad, "w") as fh:
    fh.write("{not json at all")
residual_model.FIT_PATH = bad
residual_model.reset_cache()
check("a corrupt file falls back to the Gamma",
      over_probability(MEAN, SD, 40.0, skewed=True, market="RECEIVING_YARDS"),
      over_probability(MEAN, SD, 40.0, skewed=True))

residual_model.FIT_PATH = os.path.join(tmpdir, "does-not-exist.json")
residual_model.reset_cache()
check("a missing file falls back to the Gamma",
      over_probability(MEAN, SD, 40.0, skewed=True, market="RECEIVING_YARDS"),
      over_probability(MEAN, SD, 40.0, skewed=True))

# A fit built on too few samples is noisier than the Gamma it would replace,
# so it must be ignored rather than trusted.
thin = os.path.join(tmpdir, "thin.json")
with open(thin, "w") as fh:
    json.dump({"markets": {"RECEIVING_YARDS": {
        "n": 12, "sd": 1.0, "skew": 0.0, "kurtosis": 3.0,
        "quantiles": quantiles_of(ZS[:12])}}}, fh)
residual_model.FIT_PATH = thin
residual_model.reset_cache()
check("a fit below the sample threshold is ignored",
      over_probability(MEAN, SD, 40.0, skewed=True, market="RECEIVING_YARDS"),
      over_probability(MEAN, SD, 40.0, skewed=True))

residual_model.FIT_PATH = original_path
residual_model.reset_cache()

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
