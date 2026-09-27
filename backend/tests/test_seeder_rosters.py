"""
Roster currency.

Reported by a tester: "the rosters are from last year... Likely was still on
the Ravens, and I couldn't find JK Dobbins on the site."

Both symptoms came from one line. `drop_duplicates(subset=['player_id'])`
defaults to keep='first', and import_seasonal_rosters returns seasons in
ASCENDING order - so every player was filed under the team he played for in
the earliest season of the window. Likely's first appearance is 2022 (Ravens).
Dobbins wasn't missing at all; he was on Baltimore's roster screen, from 2021.

Nothing here touches the network: the dedupe is pure pandas, which is the
point - this failure was never about the data source.
"""
import os
import sys
import types

os.environ.setdefault("DATABASE_URL", "sqlite://")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

import pandas as pd
from database.data_seeder import dedupe_to_latest_season

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# Ascending seasons, exactly as import_seasonal_rosters returns them.
rosters = pd.DataFrame({
    "season":      [2022, 2023, 2024, 2025, 2026,  2021, 2022, 2024, 2025, 2026,  2024],
    "player_id":   ["LIKELY"] * 5 + ["DOBBINS"] * 5 + ["RETIRED"],
    "player_name": ["Isaiah Likely"] * 5 + ["J.K. Dobbins"] * 5 + ["Old Timer"],
    "position":    ["TE"] * 5 + ["RB"] * 5 + ["QB"],
    "team":        ["BAL", "BAL", "BAL", "NYG", "NYG",
                    "BAL", "BAL", "LAC", "DEN", "DEN",
                    "CHI"],
    # A column the function must drop rather than choke on.
    "jersey_number": [80] * 11,
})

print("--- the reported bug ---")
# What the old code did, reproduced so the regression is visible and not just
# asserted against.
old = rosters.drop_duplicates(subset=["player_id"])
check("old code filed Likely under his 2022 team",
      old[old.player_id == "LIKELY"].team.iloc[0], "BAL")
check("old code filed Dobbins under his 2021 team",
      old[old.player_id == "DOBBINS"].team.iloc[0], "BAL")

print("--- after the fix ---")
new = dedupe_to_latest_season(rosters)
check("one row per player", len(new), 3)
check("Likely on his current team",
      new[new.player_id == "LIKELY"].team.iloc[0], "NYG")
check("Dobbins on his current team",
      new[new.player_id == "DOBBINS"].team.iloc[0], "DEN")
check("a player whose last season is older still resolves",
      new[new.player_id == "RETIRED"].team.iloc[0], "CHI")
check("season kept as roster_season", ("season" in new.columns, "roster_season" in new.columns), (False, True))
check("a retired player's roster_season is his last one",
      int(new[new.player_id == "RETIRED"].roster_season.iloc[0]), 2024)
check("extra source columns dropped", "jersey_number" in new.columns, False)
check("kept columns are what to_sql expects",
      sorted(new.columns.tolist()), ["player_id", "player_name", "position", "roster_season", "team"])

print("--- order independence ---")
# nflverse has changed row ordering before. The result must come from the
# season column, not from however the rows happened to arrive.
shuffled = rosters.sample(frac=1.0, random_state=11)
check("shuffled input gives the same answer",
      dedupe_to_latest_season(shuffled)
      .sort_values("player_id").team.tolist(),
      new.sort_values("player_id").team.tolist())

# Descending input is the case that would silently invert a keep='last' fix if
# it relied on arrival order instead of sorting.
descending = rosters.sort_values("season", ascending=False)
check("descending input gives the same answer",
      dedupe_to_latest_season(descending)
      .sort_values("player_id").team.tolist(),
      new.sort_values("player_id").team.tolist())

# --- Weekly overlay: currency and status ------------------------------------------
from database import data_seeder  # noqa: E402

weekly = pd.DataFrame({
    "season": [2026] * 5,
    "week":   [3, 3, 3, 3, 3],
    "player_id": ["LIKELY", "DOBBINS", "DOBBINS", "CUTME", "IRGUY"],
    "team":   ["NYG", "BUF", "DEN", "KC", "DEN"],
    # Dobbins cut by Buffalo and on Denver's roster the same week.
    "status": ["ACT", "CUT", "ACT", "CUT", "RES"],
})
sys.modules["nfl_data_py"].import_weekly_rosters = lambda seasons: weekly
data_seeder.nfl = sys.modules["nfl_data_py"]
players = pd.DataFrame({
    "id": ["LIKELY", "DOBBINS", "RETIRED", "CUTME", "IRGUY"],
    "display_name": list("abcde"), "position": ["TE", "RB", "QB", "WR", "WR"],
    "team_abbr": ["BAL", "BAL", "CHI", "KC", "DEN"],
    "roster_season": [2025, 2025, 2024, 2026, 2026],
})
out = data_seeder._apply_current_rosters(players, 2026).set_index("id")
check("same-week cut + signing: the signing wins",
      (out.loc["DOBBINS", "team_abbr"], out.loc["DOBBINS", "roster_status"]), ("DEN", "ACT"))
check("on this season's weekly roster -> roster_season is this season",
      int(out.loc["LIKELY", "roster_season"]), 2026)
check("absent from the weekly roster: season and status untouched",
      (int(out.loc["RETIRED", "roster_season"]), out.loc["RETIRED", "roster_status"]), (2024, None))
check("cut and IR statuses recorded", (out.loc["CUTME", "roster_status"], out.loc["IRGUY", "roster_status"]),
      ("CUT", "RES"))

print(f"\n{'='*60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
