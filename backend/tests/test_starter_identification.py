"""
Starter identification on the matchup roster (main._nfl_usage, overrides).

Reported Oct 2026: Brady Cook listed as the Dolphins' QB1 off his Jets snaps,
over Malik Willis, who was starting for Miami.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_starters.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core import clock  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database import depth_override  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
T = clock.sports_today()
db.add_all([NFLTeam(id=1, team_abbr="MIA", team_name="Dolphins"), NFLTeam(id=2, team_abbr="NYJ", team_name="Jets"),
            NFLTeam(id=3, team_abbr="BUF", team_name="Bills")])
for pid, name in (("WILLIS", "Malik Willis"), ("COOK", "Brady Cook"), ("TUA", "Tua Tagovailoa")):
    db.add(NFLPlayer(id=pid, display_name=name, position="QB", team_abbr="MIA", roster_season=2026, roster_status="ACT"))
gid = 0
def game(season, day, home, away):
    global gid
    gid += 1
    db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=season, week=1, game_date=day,
                   home_team_abbr=home, away_team_abbr=away, home_score=20, away_score=17))
    return gid
def line(pid, g, team, att, snaps):
    db.add(NFLPlayerGameStats(player_id=pid, game_id=g, team_abbr=team, pass_attempts=att, offense_snaps=snaps))

# Cook: started late last season for the Jets - big numbers, other team, other season.
for i in range(6):
    line("COOK", game(2025, T - timedelta(days=300 - 7 * i), "NYJ", "BUF"), "NYJ", 36, 66)
# Tua: started MIA weeks 1-3, hurt, missed week 4. Willis: backup weeks 1-3, started week 4.
for wk in range(4):
    g = game(2026, T - timedelta(days=28 - 7 * wk), "MIA", "BUF")
    if wk < 3:
        line("TUA", g, "MIA", 34, 64)
        line("WILLIS", g, "MIA", 1, 3)
    else:
        line("WILLIS", g, "MIA", 31, 63)
upcoming = gid + 1
db.add(NFLGame(id=upcoming, game_id_str="next", season=2026, week=5, game_date=T + timedelta(days=3),
               home_team_abbr="MIA", away_team_abbr="BUF"))
gid = upcoming
db.add(User(id=1, email="t@x"))
db.commit()
client = TestClient(main.app)


def qbs():
    roster = client.get(f"/matchups/{upcoming}/roster?league=nfl").json()["home_players"]
    return [p["name"] for p in roster if p["position"] == "QB"]


order = qbs()
check("Cook's Jets snaps no longer make him the Dolphins' starter", order.index("Brady Cook") > 0, True)
check("an injured starter who missed a game is not demoted below the fill-in", order[0], "Tua Tagovailoa")

# Week 5: Tua out for good, Willis now the starter for two straight games.
g = game(2026, T - timedelta(days=1), "MIA", "BUF")
line("WILLIS", g, "MIA", 33, 65)
db.commit()
# Tua's 3 starts still average higher; the coach has named Willis - pin him.
depth_override.main(["set", "MIA", "Malik Willis", "1", "--note", "named starter"], session_factory=SessionLocal)
check("override puts Willis at QB1", qbs()[0], "Malik Willis")
depth_override.main(["clear", "MIA", "Malik Willis"], session_factory=SessionLocal)
check("clearing it hands ranking back to usage", qbs()[0], "Tua Tagovailoa")

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
