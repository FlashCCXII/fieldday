"""
Role-conditioned form (football/roles.py, NFLProjectionConfig.role_window).

A first-time starter's projection shouldn't be his backup average: built on
starter games and shrunk toward the league QB-starter average when he has
few of them. Off by default (sweep first); these tests switch it on.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_role.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLDepthOverride, NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from football.projection_engine import NFLProjectionConfig, project_nfl_player_stat  # noqa: E402
from football import roles  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
T = date(2026, 10, 10)
db.add_all([NFLTeam(id=1, team_abbr="MIA", team_name="Dolphins"), NFLTeam(id=2, team_abbr="BUF", team_name="Bills")])
db.add_all([NFLPlayer(id="WILLIS", display_name="Malik Willis", position="QB", team_abbr="MIA"),
            NFLPlayer(id="VET", display_name="Veteran Starter", position="QB", team_abbr="BUF")])
gid = 0
def g(day, home="MIA", away="BUF"):
    global gid
    gid += 1
    db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=2026, week=1, game_date=day, home_team_abbr=home,
                   away_team_abbr=away, home_score=20, away_score=17))
    return gid
# League context: a veteran starter, 240 yds a game.
for i in range(12):
    db.add(NFLPlayerGameStats(player_id="VET", game_id=g(T - timedelta(days=200 - 7 * i), "BUF", "MIA"),
                              team_abbr="BUF", pass_attempts=34, passing_yards=240, offense_snaps=64))
# Willis: 8 backup games (garbage time) then 2 starts.
for i in range(8):
    db.add(NFLPlayerGameStats(player_id="WILLIS", game_id=g(T - timedelta(days=120 - 7 * i)), team_abbr="MIA",
                              pass_attempts=3, passing_yards=20, offense_snaps=6))
for i in range(2):
    db.add(NFLPlayerGameStats(player_id="WILLIS", game_id=g(T - timedelta(days=14 - 7 * i)), team_abbr="MIA",
                              pass_attempts=32, passing_yards=230, offense_snaps=63))
db.commit()

off = project_nfl_player_stat(db, "WILLIS", 2, "passing_yards", True, as_of=T)
on = project_nfl_player_stat(db, "WILLIS", 2, "passing_yards", True, as_of=T,
                             config=NFLProjectionConfig(role_window=True, role_prior_k=4.0))
print(f"  off {off['projected']:.0f}, on {on['projected']:.0f}")
check("current role = starter, flagged as a role change", (off["current_role"], off["role_changed"]), ("starter", True))
check("off: deflated by backup games", off["projected"] < 150, True)
check("on: starter games blended with the starter average (~230-240)", 200 < on["projected"] < 250, True)

# A backup who hasn't started yet, but has been named the starter.
db.query(NFLPlayerGameStats).filter(NFLPlayerGameStats.player_id == "WILLIS",
                                    NFLPlayerGameStats.pass_attempts > 10).delete()
db.add(NFLDepthOverride(team_abbr="MIA", player_id="WILLIS", rank=1))
db.commit()
roles._AVG.clear()
named = project_nfl_player_stat(db, "WILLIS", 2, "passing_yards", True, as_of=T,
                                config=NFLProjectionConfig(role_window=True, role_prior_k=4.0))
check("named starter with no starts: the league starter average, not 20 yds",
      (named["current_role"], round(named["projected"]) in range(200, 260)), ("starter", True))
check("game labels: unknown when snaps missing (WR), not backup",
      roles.game_role("WR", types.SimpleNamespace(offense_snaps=None, targets=5)), None)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
