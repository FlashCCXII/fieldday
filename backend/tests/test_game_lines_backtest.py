"""
The game-lines backtest: its metrics, and the walk-forward guarantee.

The walk-forward part is what matters most. The NFL team engine had no
`as_of` at all - it always read the newest games - so a backtest on it would
have scored every game with that game's own result in the inputs, and come
back looking like it beat Vegas.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_gamelines.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from analysis.backtest_game_lines import (  # noqa: E402
    GameLine, load_nfl, ols_slope, paired_bootstrap, report, side_record,
)
from database.base import Base  # noqa: E402
from database.db_updater import engine, SessionLocal  # noqa: E402
from football.models import NFLGame, NFLTeam, NFLTeamGameStats  # noqa: E402
from football.team_projection_engine import get_nfl_team_projection_points_only  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# === 1. Metrics ==================================================================
print("--- metrics ---")
# Model picks the right side in 3 of 4 decided games; one push dropped; one
# game below the threshold ignored.
model = [5.0, -4.0, 6.0, 7.0, 3.2, 0.1]
book = [3.0, -1.0, 3.0, 3.0, 3.0, 0.0]
actual = [10.0, -7.0, 3.0, -2.0, 9.0, 5.0]
check("side record: push dropped, below-threshold ignored", side_record(model, book, actual, 1.0), (2, 3))
check("side record at 0: every non-push counts", side_record(model, book, actual, 0.0), (4, 5))
slope, se = ols_slope([0, 1, 2, 3, 4], [0, 2, 4, 6, 8])
check("slope of a perfect line", round(slope, 6), 2.0)
check("a model identical to the book never 'wins' the bootstrap",
      paired_bootstrap([1.0, -2.0, 3.0], [1.0, -2.0, 3.0]), 0.0)
check("a strictly better model always does",
      paired_bootstrap([0.5, -1.0, 1.0], [1.0, -2.0, 3.0]), 1.0)

# === 2. Walk-forward =============================================================
print("--- walk-forward ---")
Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
            NFLTeam(id=2, team_abbr="DEN", team_name="Broncos")])
START = date(2025, 9, 7)
for i in range(10):
    gid = 100 + i
    home_kc = i % 2 == 0
    db.add(NFLGame(id=gid, game_id_str=f"h{i}", season=2025, week=i + 1,
                   game_date=START + timedelta(days=7 * i),
                   home_team_abbr="KC" if home_kc else "DEN",
                   away_team_abbr="DEN" if home_kc else "KC",
                   home_score=24, away_score=20, spread_line=3.0, total_line=44.5))
    for tid, pf, pa in ((1, 24 if home_kc else 20, 20 if home_kc else 24),
                        (2, 20 if home_kc else 24, 24 if home_kc else 20)):
        db.add(NFLTeamGameStats(team_id=tid, game_id=gid, points_for=pf, points_against=pa))
TARGET = START + timedelta(days=70)
# The game being predicted: an absurd score. If it leaks into its own
# projection the number jumps.
db.add(NFLGame(id=200, game_id_str="target", season=2025, week=11, game_date=TARGET,
               home_team_abbr="KC", away_team_abbr="DEN", home_score=99, away_score=0,
               spread_line=3.0, total_line=44.5))
db.add(NFLTeamGameStats(team_id=1, game_id=200, points_for=99, points_against=0))
db.add(NFLTeamGameStats(team_id=2, game_id=200, points_for=0, points_against=99))
db.commit()

wf = get_nfl_team_projection_points_only(db, 1, 2, True, as_of=TARGET).projected_stat
leaky = get_nfl_team_projection_points_only(db, 1, 2, True).projected_stat
check("as_of excludes the game being predicted", wf < 30, True)
check("and without as_of it would have leaked (the bug this guards)", leaky > wf, True)

lines = load_nfl(db, 50, seed=0)
target = [g for g in lines if g.date == TARGET]
check("the loader scores the target game", len(target), 1)
if target:
    t = target[0]
    check("its projection didn't see its own 99-0", t.model_margin < 20, True)
    check("actual margin recorded", t.actual_margin, 99.0)
    check("book margin is nflverse's home-positive spread", t.book_margin, 3.0)
check("games with too little history are skipped", all(g.date > START + timedelta(days=35) for g in lines), True)

# The report runs end to end on the loader's output.
buf = []
report(lines or [GameLine(TARGET, "x", 3, 44.5, 4, 45, 99, 99)], out=buf.append)
check("report prints both markets", any("SPREAD" in l for l in buf) and any("TOTAL" in l for l in buf), True)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
