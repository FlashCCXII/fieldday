"""Teammate out -> proportional redistribution (football/redistribution.py)."""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_redist.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLInjury, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from football.projection_engine import NFLProjectionConfig, project_nfl_player_stat  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
T = date(2026, 10, 10)
db.add_all([NFLTeam(id=1, team_abbr="CIN", team_name="Bengals"), NFLTeam(id=2, team_abbr="PIT", team_name="Steelers")])
for pid, pos in (("WR1", "WR"), ("WR2", "WR"), ("TE1", "TE"), ("RB1", "RB"), ("RB2", "RB")):
    db.add(NFLPlayer(id=pid, display_name=pid, position=pos, team_abbr="CIN"))
for i in range(8):
    gid = i + 1
    db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=2026, week=i + 1, game_date=T - timedelta(days=7 * (8 - i)),
                   home_team_abbr="CIN", away_team_abbr="PIT", home_score=24, away_score=20))
    for pid, tg, ca in (("WR1", 10, 0), ("WR2", 6, 0), ("TE1", 4, 0), ("RB1", 2, 15), ("RB2", 1, 5)):
        db.add(NFLPlayerGameStats(player_id=pid, game_id=gid, team_abbr="CIN", targets=tg, receptions=tg * 0.6,
                                  receiving_yards=tg * 8, rushing_attempts=ca, rushing_yards=ca * 4, offense_snaps=50))
db.add(NFLGame(id=99, game_id_str="next", season=2026, week=9, game_date=T + timedelta(days=3),
               home_team_abbr="CIN", away_team_abbr="PIT"))
db.add(NFLInjury(player_id="WR1", season=2026, week=9, team_abbr="CIN", report_status="Out", as_of_safe=True))
db.add(NFLInjury(player_id="RB1", season=2026, week=9, team_abbr="CIN", report_status="Questionable", as_of_safe=True))
db.commit()

on = NFLProjectionConfig(w_redistribution=1.0)
base = project_nfl_player_stat(db, "WR2", 2, "receiving_yards", True, config=NFLProjectionConfig(track_teammates=True))
boosted = project_nfl_player_stat(db, "WR2", 2, "receiving_yards", True, config=on)
ratio = boosted["projected"] / base["projected"]
# WR1 had 10/23 targets; the other 13/23 absorb them: x(1 + 10/13) = 1.77, capped at 1.5
check("WR2 absorbs WR1's targets (capped at x1.5)", round(ratio, 2), 1.5)
check("the absent teammate is named", [a["name"] for a in boosted["teammates_out"]], ["WR1"])
check("off: tracked (for the backtest), not applied", (base["redistribution_factor"], bool(base["teammates_out"])), (1.0, True))
te = project_nfl_player_stat(db, "TE1", 2, "targets", True, config=on)
check("spillover: the TE gets more targets too", te["redistribution_factor"] > 1, True)
rb2 = project_nfl_player_stat(db, "RB2", 2, "rushing_attempts", True, config=on)
check("Questionable RB1 doesn't move RB2's carries", rb2["redistribution_factor"], 1.0)
wr1 = project_nfl_player_stat(db, "WR1", 2, "receiving_yards", True, config=on)
check("the player who's out gets no boost", wr1["redistribution_factor"], 1.0)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
