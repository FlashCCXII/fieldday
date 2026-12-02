"""core/leagues.League.season_starts and the /leagues payload (the Games page's "Offseason. Back in March.")."""
import os
import sys
import types
from datetime import date

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from core import leagues  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


dec2 = date(2026, 12, 2)
check("MLB in December: back in March", leagues.get("mlb").season_starts(dec2), date(2027, 3, 20))
check("WNBA in December: back in May", leagues.get("wnba").season_starts(dec2), date(2027, 5, 1))
check("in season: nothing to say", leagues.get("nba").season_starts(dec2), None)
check("before the start in the same year", leagues.get("mlb").season_starts(date(2027, 1, 10)), date(2027, 3, 20))
check("a season wrapping the new year (NFL in July)", leagues.get("nfl").season_starts(date(2026, 7, 1)),
      date(2026, 9, 1))

import main  # noqa: E402
rows = {r["id"]: r for r in main.list_leagues()}
check("/leagues carries it", ("season_starts" in rows["mlb"], rows["nba"]["season_starts"]), (True, None))
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
