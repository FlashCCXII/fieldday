"""
The /schedule fallback when nothing is scheduled inside the window.

Background (Sept 2026 audit, 0.4): the NBA branch fell back to
max(game_date) with no filter on whether the game had been played. The NBA
publishes its full schedule months ahead, so in the offseason the "most recent
slate" was the LAST day of the NEXT season - 2027-04-11, shown on the landing
page in September 2026 as if it were this week, with no Final badges and no
"showing a completed slate" notice (both key off is_final).

The fixture reproduces that shape exactly: a completed season in the past, and
a pre-released future season beyond the look-ahead window. Every existing test
missed it because none had future-dated unplayed games far from today.
"""
import os
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from basketball.models import Game, Team  # noqa: E402
from database.base import Base  # noqa: E402
from football.models import NFLGame, NFLTeam  # noqa: E402
import main as api  # noqa: E402

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


TODAY = date.today()
LAST_PLAYED = TODAY - timedelta(days=90)       # last season's final day
NEXT_SEASON_END = TODAY + timedelta(days=200)  # pre-released, far outside the window

db.add_all([Team(id=1, full_name="Home Team", abbreviation="HOM"),
            Team(id=2, full_name="Away Team", abbreviation="AWY")])
gid = 1
for d in (LAST_PLAYED - timedelta(days=2), LAST_PLAYED):
    db.add(Game(id=gid, game_date=d, home_team_id=1, away_team_id=2,
                home_team_score=110, away_team_score=104)); gid += 1
for d in (TODAY + timedelta(days=40), NEXT_SEASON_END):
    db.add(Game(id=gid, game_date=d, home_team_id=1, away_team_id=2)); gid += 1
db.commit()

print("NBA offseason fallback")
games = api.get_schedule(league="nba", days=8, db=db)
check("falls back to the last PLAYED date, not the last date in the table",
      {g.game_date for g in games}, {LAST_PLAYED})
check("so every game it returns is final", all(g.is_final for g in games), True)
check("and none is from the future", any(g.game_date > TODAY for g in games), False)

print("NBA in season")
db.add(Game(id=gid, game_date=TODAY + timedelta(days=2), home_team_id=1, away_team_id=2))
db.commit()
games = api.get_schedule(league="nba", days=8, db=db)
check("an upcoming game inside the window wins over any fallback",
      [g.game_date for g in games], [TODAY + timedelta(days=2)])

print("NBA with no played games at all")
db.query(Game).filter(Game.home_team_score.isnot(None)).delete()
db.query(Game).filter(Game.game_date <= TODAY + timedelta(days=8)).delete()
db.commit()
check("returns empty rather than a future slate",
      api.get_schedule(league="nba", days=8, db=db), [])

print("NFL fallback unchanged")
db.add_all([NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
            NFLTeam(id=2, team_abbr="DEN", team_name="Broncos")])
db.add(NFLGame(id=1, game_id_str="p", season=2025, week=18,
               game_date=TODAY - timedelta(days=200), home_team_abbr="KC",
               away_team_abbr="DEN", home_score=20, away_score=17))
db.add(NFLGame(id=2, game_id_str="f", season=2026, week=18,
               game_date=TODAY + timedelta(days=120), home_team_abbr="KC",
               away_team_abbr="DEN"))
db.commit()
games = api.get_schedule(league="nfl", days=8, db=db)
check("NFL still falls back to the last played week", [g.week for g in games], [18])
check("...of the played season", [g.season for g in games], [2025])

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
