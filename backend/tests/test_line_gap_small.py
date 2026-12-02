"""core/line_gap.py on lines under 5: measured in the projection's sd (Dec 2026), not skipped."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import line_gap  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


check("Raynaud: rebounds 8 vs a book's 4.5 at sd 2.3 is major", line_gap.level(8, 4.5, 2.3), "major")
check("0.5 to 0.75 sd is noticeable", line_gap.level(2.5, 1.5, 1.6), "noticeable")
check("under 0.5 sd is nothing", line_gap.level(1.9, 1.5, 1.6), None)
check("a small line without an sd still doesn't flag", line_gap.level(8, 4.5), None)
check("a zero sd doesn't divide", line_gap.level(8, 4.5, 0), None)
check("lines of 5+ keep the percent rule, sd or not", (line_gap.level(30, 75), line_gap.level(30, 75, 50)),
      ("major", "major"))
check("the sd thresholds sit where the percent rule does (0.76 / 0.48 sd on the 2 Dec snapshot)",
      (line_gap.MAJOR_SDS, line_gap.NOTICEABLE_SDS), (0.75, 0.5))
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
