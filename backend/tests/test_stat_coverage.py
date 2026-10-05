"""
Stat coverage (item 17): last-N strip for combos/rates/TDs, numeric anytime
TD (Poisson ladder), yards per carry (carry-weighted), NBA combos, and the
'+ Add stat' market list.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_stats.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from football.projection_engine import get_nfl_player_projection  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
T = date.today()
db.add_all([NFLTeam(id=1, team_abbr="SF", team_name="49ers"), NFLTeam(id=2, team_abbr="SEA", team_name="Seahawks")])
db.add(NFLPlayer(id="DEEBO", display_name="Deebo Samuel", position="WR", team_abbr="SF"))
db.add(NFLPlayer(id="RB", display_name="Back", position="RB", team_abbr="SF"))
for i in range(10):
    gid = i + 1
    db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=2025 if i < 4 else 2026, week=i + 1,
                   game_date=T - timedelta(days=7 * (10 - i)), home_team_abbr="SF", away_team_abbr="SEA",
                   home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="DEEBO", game_id=gid, team_abbr="SF", targets=8, receptions=6,
                              receiving_yards=60, rushing_attempts=3, rushing_yards=20, offense_snaps=55,
                              receiving_tds=1 if i % 3 == 0 else 0, rushing_tds=1 if i == 9 else 0))
    # One fluke: 2 carries for 40 yards; otherwise 20 carries for 80.
    car, yds = (2, 40) if i == 5 else (20, 80)
    db.add(NFLPlayerGameStats(player_id="RB", game_id=gid, team_abbr="SF", rushing_attempts=car,
                              rushing_yards=yds, offense_snaps=45))
db.commit()

td = get_nfl_player_projection(db, "DEEBO", 2, "ANYTIME_TD", True)
check("anytime TD has a Poisson ladder at 0.5/1.5/2.5/3.5", (td.ladder.start, td.ladder.step, len(td.ladder.over_pct)), (0.5, 1.0, 4))
check("over 1.5 is less likely than over 0.5", td.ladder.over_pct[1] < td.ladder.over_pct[0], True)
check("last-10 strip of rush+rec TDs, per game", [g.value for g in td.recent_games][:2], [2.0, 0.0])
check("strip spans seasons and says so", sorted({g.season for g in td.recent_games}), [2025, 2026])

combo = get_nfl_player_projection(db, "DEEBO", 2, "RUSH_REC_YARDS", True)
check("combo strip: summed per game", {g.value for g in combo.recent_games}, {80.0})

ypc = get_nfl_player_projection(db, "RB", 2, "YARDS_PER_CARRY", True)
check("YPC is carry-weighted (the 20-YPC fluke barely moves it)", 3.9 < ypc.projected_stat < 4.6, True)

client = TestClient(main.app)
mk = {m["market"]: m["default"] for m in client.get("/nfl/players/DEEBO/markets").json()}
check("+ Add stat offers rushing attempts for a WR who runs", mk.get("RUSHING_ATTEMPTS"), False)
check("and hides markets he never records", "PASSING_YARDS" in mk, False)

# NBA combo
db.add_all([Team(id=1, full_name="Lakers", abbreviation="LAL"), Team(id=2, full_name="Celtics", abbreviation="BOS"),
            Player(id=7, full_name="Guard")])
for i in range(12):
    db.add(Game(id=100 + i, game_date=T - timedelta(days=3 * (12 - i)), home_team_id=1, away_team_id=2,
                home_team_score=110, away_team_score=100, season_type=2))
    db.add(PlayerGameStats(player_id=7, game_id=100 + i, team_id=1, is_home=True, points=20, rebounds=5, assists=7,
                           steals=1, blocks=1, minutes_played=34.0))
db.commit()
from basketball.projection_engine import get_player_projection  # noqa: E402
pra = get_player_projection(db, 7, 2, "PRA", True)
check("NBA PRA projects the sum", 28 <= pra["projected_stat"] <= 36, True)
check("PRA strip summed per game", {g["value"] for g in pra["recent_games"]}, {32.0})

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
