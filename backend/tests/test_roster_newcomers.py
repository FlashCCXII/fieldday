"""
Newcomers on NHL/MLB/WNBA rosters (gamelines/props.py roster): a player traded
in or signed has no games for his NEW team yet. He used to rank last and drop
out of the default view; now he's rated on his own recent appearances.
"""
import os
import sys
import types
from datetime import timedelta

DB = "/tmp/fieldday_newcomers.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from core import clock  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines import props  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = clock.sports_today()
for tid, name in ((1, "Old Club"), (2, "New Club"), (3, "Rival")):
    db.add(LeagueTeam(id=tid, league="nhl", ext_id=str(tid), name=name, abbr=name[:3].upper()))
# The star: 10 big games for Old Club, now rostered at New Club.
db.add(LeaguePlayer(id=100, league="nhl", ext_id="100", name="Traded Star", position="C", team_id=2))
# New Club's 13 holdovers, modest ice time with New Club.
for i in range(13):
    db.add(LeaguePlayer(id=200 + i, league="nhl", ext_id=str(200 + i), name=f"Holdover {i:02d}", position="C", team_id=2))
for n in range(10):
    d = TODAY - timedelta(days=2 * (10 - n))
    old = LeagueGame(id=1000 + n, league="nhl", ext_id=f"o{n}", season=2026, game_date=d,
                     home_team_id=1, away_team_id=3, home_score=3, away_score=2)
    new = LeagueGame(id=2000 + n, league="nhl", ext_id=f"n{n}", season=2026, game_date=d,
                     home_team_id=2, away_team_id=3, home_score=2, away_score=1)
    db.add_all([old, new])
    db.add(LeaguePlayerGameStat(league="nhl", game_id=old.id, player_id=100, team_id=1, usage=21.0, stats={}))
    for i in range(13):
        db.add(LeaguePlayerGameStat(league="nhl", game_id=new.id, player_id=200 + i, team_id=2, usage=12.0, stats={}))
upcoming = LeagueGame(id=3000, league="nhl", ext_id="up", season=2026, game_date=TODAY + timedelta(days=1),
                      home_team_id=2, away_team_id=3)
db.add(upcoming)
db.commit()

rows = props.roster(db, "nhl", upcoming, 2, True)
star = next(r for r in rows if r["name"] == "Traded Star")
check("the traded-in star ranks first on his new team", (star["depth_rank"], star["usage"]), (1, 21.0))
check("and is in the default view", star["is_primary"], True)
check("all 14 rostered players listed", len(rows), 14)
check("the Old Club roster doesn't list him", any(r["name"] == "Traded Star" for r in props.roster(db, "nhl", upcoming, 1, False)),
      False)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
