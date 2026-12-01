"""Far from the posted line (core/line_gap.py): not featured, and the same thresholds as the frontend."""
import os
import re
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import availability.models  # noqa: E402,F401
import odds.models  # noqa: E402,F401
from core import line_gap  # noqa: E402
from database.base import Base  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


check("backup turned starter: 30 projected vs a 75 line", line_gap.level(30, 75), "major")
check("25-40% is noticeable", line_gap.level(70, 100), "noticeable")
check("close: nothing", line_gap.level(85, 100), None)
check("small lines never flag", line_gap.level(0.1, 1.5), None)
check("no line: nothing", line_gap.level(30, None), None)

# Same thresholds in the frontend.
js = open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "frontend", "src", "utils", "lineGap.js")).read()
nums = {k: float(v) for k, v in re.findall(r"export const (\w+) = ([\d.]+);", js)}
check("frontend thresholds match", (nums.get("MIN_LINE"), nums.get("NOTICEABLE"), nums.get("MAJOR")),
      (line_gap.MIN_LINE, line_gap.NOTICEABLE, line_gap.MAJOR))

# --- Top Picks ------------------------------------------------------------------------------
engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
today = date.today()
db.add_all([NFLTeam(id=1, team_abbr="NYG", team_name="Giants"), NFLTeam(id=2, team_abbr="DAL", team_name="Cowboys"),
            NFLPlayer(id="rb", display_name="Backup Back", position="RB", team_abbr="NYG")])
for i in range(8):
    db.add(NFLGame(id=i + 1, game_id_str=f"g{i}", season=2026, week=i + 1, game_date=today - timedelta(days=7 * (8 - i)),
                   home_team_abbr="NYG", away_team_abbr="DAL", home_score=20, away_score=17))
    db.add(NFLPlayerGameStats(player_id="rb", game_id=i + 1, team_abbr="NYG", rushing_attempts=14, rushing_yards=60,
                              targets=3, offense_snaps=40))
db.add(NFLGame(id=99, game_id_str="next", season=2026, week=9, game_date=today + timedelta(days=3), kickoff_time="13:00",
               home_team_abbr="NYG", away_team_abbr="DAL"))
db.commit()

import main  # noqa: E402

orig_proj, orig_pre = main.get_nfl_player_projection, main.odds_lookup.preload
main.get_nfl_player_projection = lambda db_, pid, opp, prop, home, *a, **k: (
    {"projected_stat": 30.0, "upper_bound": 40.0, "analysis": {"recent_avg": 32.0}} if prop == "RUSHING_YARDS" else None)
posted = {"line": 75.0}
main.odds_lookup.preload = lambda db_, league: (lambda subject, market: [
    {"line": posted["line"], "book": "prizepicks"}] if market == "RUSHING_YARDS" else [])


def picks():
    main._TOP_PICKS_CACHE.clear()
    return {(p.player_id, p.prop): p for p in main.get_top_picks(league="nfl", days=8, limit=25, game_id=None, db=db)}


check("posted line 75 vs projected 30: not featured", ("rb", "RUSHING_YARDS") in picks(), False)
posted["line"] = 36.5
check("posted line 36.5 vs projected 30 (18% gap): featured", ("rb", "RUSHING_YARDS") in picks(), True)
main.get_nfl_player_projection, main.odds_lookup.preload = orig_proj, orig_pre

db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
