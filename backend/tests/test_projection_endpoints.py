"""
The projection summary endpoints must return NUMBERS, not nulls.

This exists because that exact failure shipped twice, in opposite directions.
The two engines return different shapes for the same answer:

    basketball.get_player_projection  -> dict
    football.get_nfl_player_projection -> Pydantic model on success,
                                          {"error": ...} dict on failure

A summary endpoint that assumes one shape raises nothing against the other - it
just records None for every stat, the response validates cleanly against its
Optional[float] model, and the UI shows "No projection data" with an empty log.
Asserting 200 is useless here; only asserting real values catches it.
"""
import os
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite:////tmp/fieldday_projtest.db"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

if os.path.exists("/tmp/fieldday_projtest.db"):
    os.remove("/tmp/fieldday_projtest.db")

import main
from fastapi.testclient import TestClient
from database.base import Base
from database.db_updater import engine, SessionLocal
from basketball.models import Game, Player, PlayerGameStats, Team, TeamGameStats
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam, NFLTeamGameStats

Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = date.today()

db.add_all([
    NFLTeam(id=12, team_abbr="HOU", team_name="Texans"),
    NFLTeam(id=17, team_abbr="KC", team_name="Chiefs"),
    NFLPlayer(id="QB1", display_name="Test QB", position="QB", team_abbr="KC"),
    Team(id=12, full_name="Lakers", abbreviation="LAL"),
    Team(id=17, full_name="Celtics", abbreviation="BOS"),
    Player(id=100, full_name="Test Guard"),
])
db.commit()

# Enough completed games for both engines to have a pool to work from.
for i in range(12):
    gid = 1000 + i
    db.add(NFLGame(id=gid, game_id_str=f"g{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(12 - i) * 7),
                   home_team_abbr="KC" if i % 2 else "HOU",
                   away_team_abbr="HOU" if i % 2 else "KC",
                   home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="QB1", game_id=gid, team_abbr="KC",
                              passing_yards=240.0 + i * 5, passing_tds=2,
                              interceptions=1.0, pass_attempts=32, pass_completions=21,
                              rushing_yards=20.0, longest_pass=41, offense_snaps=62))
    for tid, pf, pa in ((17, 24, 20), (12, 20, 24)):
        db.add(NFLTeamGameStats(team_id=tid, game_id=gid, points_for=pf, points_against=pa,
                                total_yards=350, passing_yards=250, rushing_yards=100,
                                yards_allowed=330, passing_yards_allowed=230,
                                rushing_yards_allowed=100, sacks=2, interceptions_forced=1))

for i in range(15):
    gid = 3000 + i
    db.add(Game(id=gid, game_date=TODAY - timedelta(days=(15 - i) * 3),
                home_team_id=17 if i % 2 else 12, away_team_id=12 if i % 2 else 17,
                home_team_score=110, away_team_score=104))
    db.add(PlayerGameStats(player_id=100, game_id=gid, team_id=12, is_home=(i % 2 == 0),
                           points=24 + i % 5, rebounds=6, assists=5, steals=1, blocks=1,
                           turnovers=3, field_goals_made=9, field_goals_attempted=18,
                           three_pointers_made=3, three_pointers_attempted=8,
                           free_throws_made=3, free_throws_attempted=4, minutes_played=34.0))
    for tid in (12, 17):
        db.add(TeamGameStats(team_id=tid, game_id=gid, is_home=(tid == 17),
                             points=110 if tid == 17 else 104,
                             opponent_points=104 if tid == 17 else 110,
                             rebounds=44, assists=25, steals=7, blocks=5, turnovers=13,
                             field_goals_made=40, field_goals_attempted=88,
                             three_pointers_made=13, three_pointers_attempted=35,
                             free_throws_made=17, free_throws_attempted=21))
db.commit()

client = TestClient(main.app)
PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def populated(payload, keys):
    """How many of `keys` came back with a real value."""
    return sum(1 for k in keys if payload.get(k) is not None)


print("--- NFL player summary ---")
r = client.get("/nfl/projections/summary/player"
               "?player_id=QB1&opponent_team_id=12&is_home=false")
check("200", r.status_code, 200)
nfl_player = r.json()
# The regression: every key present, every value null.
check("not all null", populated(nfl_player, nfl_player.keys()) > 0, True)
check("passing yards is a number", isinstance(nfl_player["PASSING_YARDS"], float), True)
check("passing yards is plausible", 200 < nfl_player["PASSING_YARDS"] < 400, True)
check("interceptions populated", nfl_player["INTERCEPTIONS"] is not None, True)
check("longest pass populated (added to the schema)",
      nfl_player["LONGEST_PASS"] is not None, True)

print("--- NFL team summary ---")
r = client.get("/nfl/projections/summary/team"
               "?team_id=17&opponent_team_id=12&is_home=false")
check("200", r.status_code, 200)
nfl_team = r.json()
check("not all null", populated(nfl_team, nfl_team.keys()) > 0, True)
check("team points populated", nfl_team["TEAM_POINTS"] is not None, True)
check("moneyline resolves to a team NAME", isinstance(nfl_team["MONEYLINE"], str), True)

print("--- NBA player summary ---")
r = client.get("/projections/summary?player_id=100&opponent_team_id=17&is_home=false")
check("200", r.status_code, 200)
nba_player = r.json()
check("not all null", populated(nba_player, nba_player.keys()) > 0, True)
check("points populated", nba_player["PTS"] is not None, True)
# The frontend's STAT_LABELS keys off these exact strings; an alias mismatch
# would render an empty tile rather than erroring.
check("3PM uses the aliased key", "3PM" in nba_player, True)

print("--- NBA team summary ---")
r = client.get("/team-projections/summary?team_id=12&opponent_team_id=17&is_home=false")
check("200", r.status_code, 200)
nba_team = r.json()
check("not all null", populated(nba_team, nba_team.keys()) > 0, True)
check("moneyline resolves to a team NAME", isinstance(nba_team["MONEYLINE"], str), True)

print("--- shape-agnostic accessor ---")
from main import projection_field


class Model:
    def __init__(self):
        self.projected_stat = 12.5
        self.analysis = type("A", (), {"winner_name": "Chiefs"})()


check("reads a model", projection_field(Model(), "projected_stat"), 12.5)
check("reads a dict", projection_field({"projected_stat": 12.5}, "projected_stat"), 12.5)
check("reads nested on a model",
      projection_field(Model(), "analysis", "winner_name"), "Chiefs")
check("reads nested on a dict",
      projection_field({"analysis": {"winner_name": "Celtics"}}, "analysis", "winner_name"),
      "Celtics")
check("error dict yields None",
      projection_field({"error": "no data"}, "projected_stat"), None)
check("missing key yields None", projection_field({}, "projected_stat"), None)
check("None input yields None", projection_field(None, "projected_stat"), None)

print(f"\n{'='*60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove("/tmp/fieldday_projtest.db")
sys.exit(1 if FAIL else 0)
