"""The two team-market bugs, pinned so they can't come back."""
import os, sys, types
from datetime import date, timedelta
os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, ".")
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from database.base import Base
from football.models import NFLGame, NFLTeam, NFLTeamGameStats
from football.team_projection_engine import (
    NFL_VALID_TEAM_STATS, get_nfl_team_projection,
)

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
QUERIES = []
@event.listens_for(engine, "after_cursor_execute")
def _c(*a, **k): QUERIES.append(1)

db.add_all([NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
            NFLTeam(id=2, team_abbr="DEN", team_name="Broncos")])
for i in range(20):
    gid = 900 + i
    db.add(NFLGame(id=gid, game_id_str=f"g{i}", season=2026, week=i+1,
                   game_date=date(2026,9,1)+timedelta(days=i*7),
                   home_team_abbr="KC" if i%2 else "DEN",
                   away_team_abbr="DEN" if i%2 else "KC",
                   home_score=24, away_score=20))
    for tid in (1,2):
        db.add(NFLTeamGameStats(team_id=tid, game_id=gid, points_for=24,
                                points_against=20, total_yards=350,
                                passing_yards=240, rushing_yards=110))
db.commit()

PASS, FAIL = [], []
def check(n, g, w): (PASS if g == w else FAIL).append((n, g, w))

QUERIES.clear()
get_nfl_team_projection(db, 1, 2, "TEAM_POINTS", True)
n = len(QUERIES)
print(f"  TEAM_POINTS: {n} queries")
# It was 3,894 - infinite mutual recursion that only stopped at Python's
# recursion limit, with a bare `except:` hiding the RecursionError.
check("TEAM_POINTS does not recurse", n < 50, True)

QUERIES.clear()
for prop in NFL_VALID_TEAM_STATS:
    try: get_nfl_team_projection(db, 1, 2, prop, True)
    except Exception: pass
n = len(QUERIES)
print(f"  full summary ({len(NFL_VALID_TEAM_STATS)} markets): {n} queries")
# Was 4,123. At Render's ~40ms a round trip that was about 165 seconds.
check("a full team summary stays cheap", n < 200, True)

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
for n_, g, w in FAIL: print(f"FAIL {n_}: got {g!r} want {w!r}")
sys.exit(1 if FAIL else 0)
