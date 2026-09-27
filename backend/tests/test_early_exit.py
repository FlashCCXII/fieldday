"""
Games cut short (injury, ejection, benching) - core/projection_math.early_exit_flags
and its use in the NFL engine. Off by default until the sweep decides.
"""
import os
import sys

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", __import__("types").ModuleType("nfl_data_py"))

from core.projection_math import early_exit_flags, weighted_mean, decayed_weights  # noqa: E402
from football.projection_engine import NFLProjectionConfig  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# A starting QB (~62 snaps) who left the latest game after 11.
snaps = [11, 64, 60, 63, 58, 66, 61, 62, 59, 65]
check("the short game is flagged, nothing else", early_exit_flags(snaps, 0.5),
      [True] + [False] * 9)
check("off by default", NFLProjectionConfig().early_exit_ratio, None)
check("ratio None -> no flags", early_exit_flags(snaps, None), [False] * 10)
check("missing snaps are never flagged", early_exit_flags([None, 60, 62, 61], 0.5), [False] * 4)
check("too few known games -> no flags", early_exit_flags([5, 60], 0.5), [False, False])
check("median reference: two short games don't hide each other",
      early_exit_flags([10, 12, 60, 61, 62, 63], 0.5), [True, True, False, False, False, False])

# What it does to the number: 18 yards latest, ~240 otherwise, half-life 4.
yards = [18, 245, 230, 255, 238, 226, 250, 241, 233, 247]
w = decayed_weights(len(yards), 4.0)
live = weighted_mean(yards, w)
dropped = weighted_mean(yards, [wi * (0.0 if c else 1.0) for wi, c in zip(w, early_exit_flags(snaps, 0.5))])
print(f"  baseline with the 18-yard game: {live:.1f}, without: {dropped:.1f}")
check("the partial game costs ~40 yards when counted at full weight", 35 < dropped - live < 50, True)

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
