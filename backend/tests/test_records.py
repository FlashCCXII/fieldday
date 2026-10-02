"""Team records on matchups (core/records.py): regular season, every league."""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_records.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from basketball.models import Game, Team  # noqa: E402
from core import clock, records  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLTeam  # noqa: E402
from gamelines.models import LeagueGame, LeagueTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
T = clock.sports_today()
db.add_all([NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"), NFLTeam(id=2, team_abbr="BUF", team_name="Bills"),
            NFLTeam(id=3, team_abbr="LAR", team_name="Rams")])
past = T - timedelta(days=7)
db.add_all([
    NFLGame(id=1, game_id_str="a", season=2026, week=1, game_date=past - timedelta(days=21), home_team_abbr="KC", away_team_abbr="BUF", home_score=27, away_score=20),
    NFLGame(id=2, game_id_str="b", season=2026, week=2, game_date=past - timedelta(days=14), home_team_abbr="LAR", away_team_abbr="KC", home_score=17, away_score=24),
    NFLGame(id=3, game_id_str="c", season=2026, week=3, game_date=past, home_team_abbr="BUF", away_team_abbr="LAR", home_score=20, away_score=20),
    NFLGame(id=4, game_id_str="d", season=2025, week=19, game_date=past - timedelta(days=200), home_team_abbr="KC", away_team_abbr="BUF", home_score=10, away_score=30),
    NFLGame(id=9, game_id_str="next", season=2026, week=4, game_date=T + timedelta(days=2), home_team_abbr="KC", away_team_abbr="LAR"),
])
db.add_all([Team(id=1, full_name="Celtics", abbreviation="BOS"), Team(id=2, full_name="Knicks", abbreviation="NYK")])
db.add_all([
    Game(id=100, game_date=T - timedelta(days=3), home_team_id=1, away_team_id=2, home_team_score=110, away_team_score=100, season_type=2),
    Game(id=101, game_date=T - timedelta(days=2), home_team_id=2, away_team_id=1, home_team_score=99, away_team_score=95, season_type=1),
    Game(id=102, game_date=T + timedelta(days=1), home_team_id=1, away_team_id=2),
])
db.add_all([LeagueTeam(id=1, league="cfb", ext_id="1", name="Alabama", abbr="ALA"),
            LeagueTeam(id=2, league="cfb", ext_id="2", name="Auburn", abbr="AUB")])
db.add_all([
    LeagueGame(id=50, league="cfb", ext_id="x", season=2026, week=4, season_type="regular", game_date=past,
               home_team_id=1, away_team_id=2, home_score=31, away_score=10),
    LeagueGame(id=51, league="cfb", ext_id="y", season=2026, week=5, season_type="regular", game_date=T + timedelta(days=2),
               home_team_id=2, away_team_id=1),
])
db.commit()
records.clear()

client = TestClient(main.app)
nfl = {g["game_id"]: g for g in client.get("/schedule?league=nfl").json()}
check("NFL: KC 2-0, Rams 0-1-1 (tie shown, postseason excluded)",
      (nfl[9]["home_record"], nfl[9]["away_record"]), ("2-0", "0-1-1"))
nba = {g["game_id"]: g for g in client.get("/schedule?league=nba").json()}
check("NBA: preseason game not counted", (nba[102]["home_record"], nba[102]["away_record"]), ("1-0", "0-1"))
cfb = {g["game_id"]: g for g in client.get("/leagues/cfb/schedule").json()}
check("CFB: records from league_games", (cfb[51]["home_record"], cfb[51]["away_record"]), ("0-1", "1-0"))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
