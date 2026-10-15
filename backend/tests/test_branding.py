"""
Team colours, logos and headshots: the imagery policy, enforced at the API.

Decided Sept 2026 (docs/DESIGN-SYSTEM.md, "Imagery"): the app draws its own
team badges and player avatars by default. Real logos and headshots are wired
up but only SERVED when SHOW_TEAM_LOGOS / SHOW_PLAYER_HEADSHOTS are on, because
logos are league trademarks and headshots are someone's copyrighted photos of
players whose likeness their union licenses.

The property that matters most: with the switches OFF, no image URL leaves the
server, from ANY endpoint. The frontend has no flag of its own - it shows an
image whenever it gets a URL - so a leak here would put an unlicensed photo on
screen with nothing else to stop it.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:////tmp/fieldday_brandtest.db"
os.environ.pop("SHOW_TEAM_LOGOS", None)
os.environ.pop("SHOW_PLAYER_HEADSHOTS", None)
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists("/tmp/fieldday_brandtest.db"):
    os.remove("/tmp/fieldday_brandtest.db")

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from core import branding  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- 1. Colour normalisation ---------------------------------------------------
print("1. colours")
check("nflverse format kept", branding.normalize_color("#E31837"), "#E31837")
check("hoopR format (no #, lowercase) normalised", branding.normalize_color("e31837"), "#E31837")
check("junk dropped, not passed through", branding.normalize_color("red"), None)
check("short hex dropped", branding.normalize_color("#fff"), None)
check("None stays None", branding.normalize_color(None), None)

# --- Fixture ------------------------------------------------------------------
Base.metadata.create_all(engine)
db = SessionLocal()
T = date.today()
db.add_all([
    User(id=1, email="t@example.com", age_confirmed_at=datetime(2026, 1, 1)),
    NFLTeam(id=1, team_abbr="KC", team_name="Chiefs", team_color="#E31837",
            team_color2="#FFB81C", team_logo_espn="https://a.espncdn.com/i/teamlogos/nfl/500/kc.png"),
    NFLTeam(id=2, team_abbr="DEN", team_name="Broncos", team_color="#FB4F14"),
    NFLPlayer(id="WR1", display_name="Receiver", position="WR", team_abbr="KC",
              headshot_url="https://static.www.nfl.com/image/private/wr1.png"),
    NFLGame(id=10, game_id_str="g10", season=2026, week=1, game_date=T - timedelta(days=7),
            home_team_abbr="KC", away_team_abbr="DEN", home_score=20, away_score=17),
    NFLGame(id=11, game_id_str="g11", season=2026, week=2, game_date=T + timedelta(days=2),
            home_team_abbr="KC", away_team_abbr="DEN", kickoff_time="20:15",
            spread_line=-3.5, total_line=44.5),
    Team(id=12, full_name="Lakers", abbreviation="LAL", color="552583",
         alternate_color="fdb927", logo_url="https://a.espncdn.com/i/teamlogos/nba/500/lal.png"),
    Team(id=17, full_name="Celtics", abbreviation="BOS", color="007a33"),
    Player(id=100, full_name="Star"),
    Game(id=900, game_date=T - timedelta(days=3), home_team_id=17, away_team_id=12,
         home_team_score=110, away_team_score=104),
    Game(id=901, game_date=T + timedelta(days=1), home_team_id=17, away_team_id=12),
])
db.commit()
db.add(NFLPlayerGameStats(player_id="WR1", game_id=10, team_abbr="KC", offense_snaps=55,
                          receiving_yards=70.0, receptions=5))
db.add(PlayerGameStats(player_id=100, game_id=900, team_id=12, is_home=False, points=28,
                       rebounds=9, assists=11, minutes_played=36.0))
db.commit()
main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)


def all_urls(obj):
    """Every string in a JSON payload that looks like an image URL."""
    if isinstance(obj, dict):
        return [u for v in obj.values() for u in all_urls(v)]
    if isinstance(obj, list):
        return [u for v in obj for u in all_urls(v)]
    return [obj] if isinstance(obj, str) and obj.startswith("http") else []


def payloads():
    bet = client.post("/bets/batch", json={"bets": [
        {"sport": "FOOTBALL", "prop_type": "RECEIVING_YARDS", "line": 60.5, "direction": "OVER",
         "is_home": True, "opponent_team_id": 2, "nfl_player_id": "WR1", "nfl_game_id": 11},
        {"sport": "BASKETBALL", "prop_type": "PTS", "line": 25.5, "direction": "OVER",
         "is_home": False, "opponent_team_id": 17, "basketball_player_id": 100,
         "basketball_game_id": 901},
    ]}).json()
    return {
        "nfl schedule": client.get("/schedule?league=nfl").json(),
        "nba schedule": client.get("/schedule?league=nba").json(),
        "nfl roster": client.get("/matchups/11/roster?league=nfl").json(),
        "nba roster": client.get("/matchups/901/roster?league=nba").json(),
        "bets": bet,
        "history": client.get("/bets/me").json(),
    }


# --- 2. Switches OFF (the default) ----------------------------------------------
print("2. default: no image URLs anywhere")
off = payloads()
for name, body in off.items():
    check(f"{name}: no image URL leaves the server", all_urls(body), [])

sched = off["nfl schedule"][0]
check("colours ARE served (they draw our own badge)",
      (sched["home_brand"]["color"], sched["home_brand"]["color2"], sched["away_brand"]["color"]),
      ("#E31837", "#FFB81C", "#FB4F14"))
check("kickoff, spread and total are on the schedule",
      (sched["kickoff_time"], sched["spread_line"], sched["total_line"]), ("20:15", -3.5, 44.5))
nba = off["nba schedule"][0]
check("NBA colours arrive normalised from hoopR format",
      (nba["away_brand"]["color"], nba["away_brand"]["color2"]), ("#552583", "#FDB927"))
wr = [p for p in off["nfl roster"]["home_players"] if p["id"] == "WR1"][0]
check("roster players carry their team colour", wr["team_color"], "#E31837")
check("bets carry the subject's team brand",
      off["bets"][0]["team_brand"]["abbr"], "KC")
check("NBA player bets resolve the team from the latest box score",
      off["bets"][1]["team_brand"]["abbr"], "LAL")

# --- 3. Switches ON --------------------------------------------------------------
print("3. switches on")
os.environ["SHOW_TEAM_LOGOS"] = "true"
os.environ["SHOW_PLAYER_HEADSHOTS"] = "true"
on = payloads()
check("team logo served when SHOW_TEAM_LOGOS is on",
      on["nfl schedule"][0]["home_brand"]["logo_url"],
      "https://a.espncdn.com/i/teamlogos/nfl/500/kc.png")
wr_on = [p for p in on["nfl roster"]["home_players"] if p["id"] == "WR1"][0]
check("NFL headshot served when SHOW_PLAYER_HEADSHOTS is on", wr_on["headshot_url"],
      "https://static.www.nfl.com/image/private/wr1.png")
nba_p = on["nba roster"]["away_players"][0]
check("NBA headshot derived from the ESPN athlete id",
      nba_p["headshot_url"], "https://a.espncdn.com/i/headshots/nba/players/full/100.png")
check("bet history carries the headshot too",
      on["history"][0]["headshot_url"] is not None, True)

os.environ["SHOW_TEAM_LOGOS"] = "true"
os.environ["SHOW_PLAYER_HEADSHOTS"] = "false"
mixed = payloads()
check("the switches are independent: logos on, headshots off",
      ([p["headshot_url"] for p in mixed["nfl roster"]["home_players"]],
       mixed["nfl schedule"][0]["home_brand"]["logo_url"] is not None),
      ([None], True))
os.environ.pop("SHOW_TEAM_LOGOS", None)
os.environ.pop("SHOW_PLAYER_HEADSHOTS", None)

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
db.close()
os.remove("/tmp/fieldday_brandtest.db")
sys.exit(1 if FAIL else 0)
