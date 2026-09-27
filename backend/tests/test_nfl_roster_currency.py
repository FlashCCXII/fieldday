"""
Matchup rosters list players on a roster NOW, not everyone who was ever on the
team in the five seasons nfl_players spans.

Reported 26 Sept 2026: Philip Rivers listed as the Colts' QB1, Matt Ryan on
the Falcons. Their rows are kept (old games and bets point at them) but the
roster endpoint must not offer them.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_rostercur.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLTeam  # noqa: E402
from football.roster import is_current  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- the rule ------------------------------------------------------------------------
check("current season, active", is_current(2026, "ACT", 2026), True)
check("retired: last roster season behind", is_current(2025, "ACT", 2026), False)
check("current season but cut", is_current(2026, "CUT", 2026), False)
check("injured reserve hidden", is_current(2026, "RES", 2026), False)
check("game-day inactive still listed", is_current(2026, "INA", 2026), True)
check("unknown code stays listed", is_current(2026, "XYZ", 2026), True)
check("not yet refreshed (NULL) stays listed", is_current(None, None, 2026), True)
check("nothing refreshed anywhere: everyone listed", is_current(2024, None, None), True)

# --- the endpoint --------------------------------------------------------------------
Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([
    User(id=1, email="t@example.com"),
    NFLTeam(id=1, team_abbr="IND", team_name="Indianapolis Colts"),
    NFLTeam(id=2, team_abbr="ATL", team_name="Atlanta Falcons"),
    NFLGame(id=10, game_id_str="2026_04_ATL_IND", season=2026, week=4,
            game_date=date.today() + timedelta(days=2), home_team_abbr="IND", away_team_abbr="ATL"),
    NFLPlayer(id="RIVERS", display_name="Philip Rivers", position="QB", team_abbr="IND",
              roster_season=2025, roster_status="ACT"),
    NFLPlayer(id="IND_QB", display_name="Current Colts QB", position="QB", team_abbr="IND",
              roster_season=2026, roster_status="ACT"),
    NFLPlayer(id="IND_IR", display_name="Colts WR on IR", position="WR", team_abbr="IND",
              roster_season=2026, roster_status="RES"),
    NFLPlayer(id="RYAN", display_name="Matt Ryan", position="QB", team_abbr="ATL",
              roster_season=2024, roster_status=None),
    NFLPlayer(id="ATL_QB", display_name="Current Falcons QB", position="QB", team_abbr="ATL",
              roster_season=2026, roster_status="ACT"),
])
db.commit()
main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)

r = client.get("/matchups/10/roster?league=nfl")
check("roster loads", r.status_code, 200)
body = r.json()
home = sorted(p["name"] for p in body["home_players"])
away = sorted(p["name"] for p in body["away_players"])
check("Colts: Rivers and the IR player hidden", home, ["Current Colts QB"])
check("Falcons: Matt Ryan hidden", away, ["Current Falcons QB"])
check("the rows themselves are kept (old bets/games point at them)",
      db.query(NFLPlayer).filter(NFLPlayer.id.in_(["RIVERS", "RYAN"])).count(), 2)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
