"""
Slate board for every league: NFL from nflverse lines, NBA from The Odds API
game lines (one 2-credit call), CFB unchanged (tests/test_cfb_api.py).
"""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_boardall.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from basketball.models import Game, Team  # noqa: E402
from core import clock  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLTeam  # noqa: E402
from odds.client import consensus_game_line  # noqa: E402
from odds.fetch import fetch_nba_game_lines  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- consensus parsing ------------------------------------------------------------------
ev = {"home_team": "Boston Celtics", "away_team": "New York Knicks", "bookmakers": [
    {"key": "draftkings", "markets": [
        {"key": "spreads", "outcomes": [{"name": "Boston Celtics", "point": -6.5}, {"name": "New York Knicks", "point": 6.5}]},
        {"key": "totals", "outcomes": [{"name": "Over", "point": 221.5}, {"name": "Under", "point": 221.5}]}]},
    {"key": "fanduel", "markets": [
        {"key": "spreads", "outcomes": [{"name": "Boston Celtics", "point": -7.5}]},
        {"key": "totals", "outcomes": [{"name": "Over", "point": 222.5}]}]},
    {"key": "betmgm", "markets": [{"key": "spreads", "outcomes": [{"name": "Boston Celtics", "point": -7.0}]}]}]}
check("home -7 across books = home margin +7 (median)", consensus_game_line(ev), (7.0, 222.0))

# --- fixtures ------------------------------------------------------------------------------
Base.metadata.create_all(engine)
db = SessionLocal()
T = clock.sports_today() + timedelta(days=2)
db.add_all([NFLTeam(id=i, team_abbr=a, team_name=n) for i, (a, n) in enumerate(
    [("KC", "Kansas City Chiefs"), ("BUF", "Buffalo Bills"), ("NYJ", "New York Jets"), ("MIA", "Miami Dolphins")], 1)])
db.add_all([
    NFLGame(id=1, game_id_str="a", season=2026, week=5, game_date=T, kickoff_time="13:00",
            home_team_abbr="KC", away_team_abbr="BUF", spread_line=2.5, total_line=51.5),
    NFLGame(id=2, game_id_str="b", season=2026, week=5, game_date=T, kickoff_time="16:25",
            home_team_abbr="NYJ", away_team_abbr="MIA", spread_line=-6.5, total_line=40.5),
])
# Next week's Thursday game, inside the 8-day window - must NOT appear.
db.add(NFLGame(id=3, game_id_str="c", season=2026, week=6, game_date=T + timedelta(days=6), kickoff_time="20:15",
               home_team_abbr="KC", away_team_abbr="MIA", spread_line=-9.5, total_line=47.5))
db.add_all([Team(id=1, full_name="Boston Celtics", abbreviation="BOS"),
            Team(id=2, full_name="New York Knicks", abbreviation="NYK")])
db.add(Game(id=900, game_date=T, home_team_id=1, away_team_id=2))
db.commit()
client = TestClient(main.app)

b = client.get("/board?league=nfl").json()
sec = {x["key"]: x for x in b["sections"]}
check("NFL board: this week's two games only (next week's Thursday excluded)",
      (b["games"], b["priced_games"]), (2, 2))
check("NFL upset watch: Bills +2.5 first, then Jets (home dog +6.5)",
      [i["team_name"] for i in sec["upsets"]["items"]], ["Buffalo Bills", "New York Jets"])
check("NFL coin flip is the 2.5 game", [i["game"]["game_id"] for i in sec["coin_flips"]["items"]], [1])
check("NFL shootout = highest total", sec["shootouts"]["items"][0]["headline"], "O/U 51.5")
check("sections use the Game Radar names", [x["title"] for x in b["sections"]],
      ["Upset Alert", "Toss-Ups", "Shootouts", "Defensive Battles", "Our Lean"])

nb = client.get("/board?league=nba").json()
check("NBA board without lines: listed, nothing priced", (nb["games"], nb["priced_games"]), (1, 0))


class FakeOdds:
    remaining = 300

    def odds(self, sport, markets, regions):
        self.args = (sport, tuple(markets), tuple(regions))
        return [dict(ev, id="x", commence_time=datetime.combine(T, datetime.min.time(), tzinfo=timezone.utc)
                     .replace(hour=23, minute=30).strftime("%Y-%m-%dT%H:%M:%SZ"))]


fo = FakeOdds()
fetch_nba_game_lines(db, fo, reserve=40, log=lambda *_: None)
check("one call, spreads+totals, US books", fo.args, ("basketball_nba", ("spreads", "totals"), ("us",)))
g = db.query(Game).get(900)
check("NBA game gets home-positive spread and total", (g.spread_line, g.total_line), (7.0, 222.0))
main._BOARD_CACHE.clear()
nb = client.get("/board?league=nba").json()
check("NBA board priced once lines land", nb["priced_games"], 1)
check("CFB still served on /board", client.get("/board?league=cfb").status_code, 200)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
