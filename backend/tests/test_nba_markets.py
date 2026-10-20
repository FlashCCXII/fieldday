"""NBA markets: free throws, fantasy score (weighted combo), and the DFS-style order."""
import os
import sys
import types
from datetime import timedelta

DB = "/tmp/fieldday_nba_markets.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from basketball.projection_engine import COMPOSITE_STATS, get_player_projection, stat_value  # noqa: E402
from core import clock  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol=0.05):
    (PASS if got is not None and abs(got - want) <= tol else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = clock.sports_today()
db.add_all([Team(id=1, full_name="Home", abbreviation="HOM"), Team(id=2, full_name="Away", abbreviation="AWY"),
            Player(id=7, full_name="Steady Star")])
# 12 identical games: 25 pts, 8 reb, 6 ast, 1 stl, 1 blk, 3 tov, 6/7 FT.
for i in range(12):
    g = Game(id=100 + i, game_date=TODAY - timedelta(days=3 * (12 - i)), home_team_id=1, away_team_id=2,
             home_team_score=110, away_team_score=100)
    db.add(g)
    db.add(PlayerGameStats(player_id=7, game_id=g.id, team_id=1, is_home=True, points=25, rebounds=8, assists=6,
                           steals=1, blocks=1, turnovers=3, field_goals_made=9, field_goals_attempted=18,
                           three_pointers_made=1, three_pointers_attempted=4, free_throws_made=6,
                           free_throws_attempted=7, minutes_played=34))
db.commit()
row = db.query(PlayerGameStats).first()

# 25 + 8*1.2 + 6*1.5 + 1*3 + 1*3 - 3 = 25 + 9.6 + 9 + 3 + 3 - 3 = 46.6
close("fantasy score settles with the DFS weights", stat_value(row, "FANTASY"), 46.6)
check("free throws settle", (stat_value(row, "ftm"), stat_value(row, "fta")), (6.0, 7.0))
check("plain combos still sum", (stat_value(row, "pra"), stat_value(row, "stocks")), (39.0, 2.0))
check("unknown market is None", stat_value(row, "dunks"), None)

proj = get_player_projection(db, 7, 2, "fantasy", is_home=True, line=40.5, direction="OVER")
close("fantasy projection ~= the weighted sum of a steady player's stats", proj.get("projected_stat"), 46.6, tol=1.5)
check("its recent games are fantasy scores", {g["value"] for g in proj.get("recent_games") or []}, {46.6})
ft = get_player_projection(db, 7, 2, "ftm", is_home=True)
close("free throws made projects", ft.get("projected_stat"), 6.0, tol=0.6)
check("turnovers carry a negative weight", COMPOSITE_STATS["fantasy"]["turnovers"], -1)

order = main.NBA_PROP_ORDER
check("DFS order: headline stats, combos and fantasy first", order[:6], ["PTS", "REB", "AST", "PRA", "FANTASY", "3PM"])
check("every market listed once", (len(order), len(set(order))), (18, 18))
check("free throws offered", ("FTM" in order, "FTA" in order), (True, True))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
