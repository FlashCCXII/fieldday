"""Consistency rating (core/consistency.py): gated per market by the backtest."""
import os
import sys
import types

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from core import consistency  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


check("validated markets only (7, from consistency_check 1 Oct 2026)",
      sum(len(v) for v in consistency.CUTOFFS.values()), 7)
check("unvalidated market -> None", consistency.rate("nfl", "RUSHING_TDS", 1, 1), None)

SAVED = {k: dict(v) for k, v in consistency.CUTOFFS.items()}
consistency.CUTOFFS["nfl"] = {"RECEIVING_YARDS": (0.6, 0.85)}
r = lambda p, s: (consistency.rate("nfl", "receiving_yards", p, s) or {}).get("level")  # noqa: E731
check("same mean, steady vs volatile", (r(60, 30), r(60, 45), r(60, 60)), ("high", "medium", "low"))
check("boundary is inclusive for the steadier tier", r(100, 60), "high")
check("no projection / no sd -> None", (r(0, 10), r(50, 0)), (None, None))
check("other league untouched", consistency.rate("nba", "RECEIVING_YARDS", 60, 30), None)
check("label and cv returned", consistency.rate("nfl", "RECEIVING_YARDS", 50, 25),
      {"level": "high", "label": "High consistency", "cv": 0.5})
consistency.CUTOFFS.clear()
consistency.CUTOFFS.update(SAVED)

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
