"""QB role change (Mac Jones, Nov 2026): the starter-lookback variant (off until tested) and the Top Picks hold-out."""
import os
import sys
import types
from dataclasses import replace
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import availability.models  # noqa: E402,F401
from database.base import Base  # noqa: E402
from football import projection_engine as pe  # noqa: E402
from football.models import NFLDepthOverride, NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
TODAY = date.today()
db.add_all([NFLTeam(id=1, team_abbr="SF", team_name="49ers"), NFLTeam(id=2, team_abbr="NYG", team_name="Giants"),
            NFLPlayer(id="mac", display_name="Backup Turned Starter", position="QB", team_abbr="SF"),
            NFLPlayer(id="purdy", display_name="Injured Starter", position="QB", team_abbr="SF"),
            NFLPlayer(id="vet", display_name="Steady Starter", position="QB", team_abbr="NYG")])
# Last season: "mac" started 8 games (~280 yards). This season: 7 backup games, then he took over.
gid = 1
for i in range(8):
    d = TODAY - timedelta(days=400 - 7 * i)
    db.add(NFLGame(id=gid, game_id_str=f"a{gid}", season=2025, week=i + 1, game_date=d, home_team_abbr="SF",
                   away_team_abbr="NYG", home_score=20, away_score=17))
    db.add(NFLPlayerGameStats(player_id="mac", game_id=gid, team_abbr="SF", pass_attempts=34, passing_yards=280,
                              pass_completions=22, passing_tds=2, offense_snaps=64))
    db.add(NFLPlayerGameStats(player_id="vet", game_id=gid, team_abbr="NYG", pass_attempts=33, passing_yards=240,
                              pass_completions=21, passing_tds=1, offense_snaps=62))
    gid += 1
for i in range(8):
    d = TODAY - timedelta(days=60 - 7 * i)
    db.add(NFLGame(id=gid, game_id_str=f"b{gid}", season=2026, week=i + 1, game_date=d, home_team_abbr="SF",
                   away_team_abbr="NYG", home_score=24, away_score=20))
    last = i == 7
    db.add(NFLPlayerGameStats(player_id="mac", game_id=gid, team_abbr="SF", pass_attempts=35 if last else 1,
                              passing_yards=225 if last else 3, pass_completions=22 if last else 1,
                              passing_tds=1 if last else 0, offense_snaps=64 if last else 5))
    if not last:
        db.add(NFLPlayerGameStats(player_id="purdy", game_id=gid, team_abbr="SF", pass_attempts=30, passing_yards=260,
                                  pass_completions=20, passing_tds=2, offense_snaps=62))
    db.add(NFLPlayerGameStats(player_id="vet", game_id=gid, team_abbr="NYG", pass_attempts=33, passing_yards=240,
                              pass_completions=21, passing_tds=1, offense_snaps=62))
    gid += 1
db.add(NFLGame(id=99, game_id_str="next", season=2026, week=9, game_date=TODAY + timedelta(days=4),
               home_team_abbr="NYG", away_team_abbr="SF"))
db.commit()

off = pe.DEFAULT_CONFIG
on = replace(pe.DEFAULT_CONFIG, qb_starter_lookback=True)
check("on by default since it passed its test (30 Nov 2026)", off.qb_starter_lookback, True)
off = replace(pe.DEFAULT_CONFIG, qb_starter_lookback=False)
check("he led SF in attempts last game: starts now", pe.qb_starts_now(db, "mac", "SF"), True)
check("the injured starter doesn't", pe.qb_starts_now(db, "purdy", "SF"), False)

r0 = pe.project_nfl_player_stat(db, "mac", 2, "passing_yards", False, config=off)
r1 = pe.project_nfl_player_stat(db, "mac", 2, "passing_yards", False, config=on)
check("off: projected off backup games (the bug) and flagged as a role change",
      (r0["projected"] < 120, r0["role_changed"], r0["qb_lookback"]), (True, True, False))
check("lookback: projected from his starter games", (200 < r1["projected"] < 320, r1["qb_lookback"]), (True, True))
check("the same in a backtest as of the game date", pe.project_nfl_player_stat(
    db, "mac", 2, "passing_yards", False, as_of=TODAY + timedelta(days=4), config=on)["qb_lookback"], True)
v0 = pe.project_nfl_player_stat(db, "vet", 1, "passing_yards", True, config=off)
v1 = pe.project_nfl_player_stat(db, "vet", 1, "passing_yards", True, config=on)
check("a QB who's been starting all along: untouched", (round(v0["projected"], 3), v1["qb_lookback"]),
      (round(v1["projected"], 3), False))
p1 = pe.project_nfl_player_stat(db, "purdy", 2, "passing_yards", False, config=on)
check("a QB who isn't starting now: untouched", p1["qb_lookback"], False)
db.add(NFLDepthOverride(team_abbr="SF", player_id="mac", rank=2))
db.commit()
from core.request_cache import clear  # noqa: E402
clear(db)
check("live: a depth override beats the last-game rule", pe.qb_starts_now(db, "mac", "SF"), False)
db.query(NFLDepthOverride).delete()
db.commit()
clear(db)

resp = pe.get_nfl_player_projection(db, "mac", 2, "PASSING_YARDS", False, config=off)
check("the API carries the role flags", (resp.analysis.role_changed, resp.analysis.current_role), (True, "starter"))
live = pe.get_nfl_player_projection(db, "mac", 2, "PASSING_YARDS", False)
check("live (lookback on): projected from his starts, flagged as a lookback",
      (200 < live.projected_stat < 320, live.analysis.qb_lookback), (True, True))

# --- Top Picks holds role-changed QBs out ---------------------------------------------------
import main  # noqa: E402

main_db = db
picks_proj = {}


def fake_projection(db_, player_id, opponent_id, prop, is_home, *a, **k):
    return picks_proj.get((player_id, prop))


orig = main.get_nfl_player_projection
main.get_nfl_player_projection = fake_projection
strong = lambda changed: {"projected_stat": 255.0, "upper_bound": 290.0,  # noqa: E731
                          "analysis": {"recent_avg": 225.0, "role_changed": changed}}
picks_proj[("mac", "PASSING_YARDS")] = strong(True)
picks_proj[("vet", "PASSING_YARDS")] = strong(False)
got = {(p.player_id, p.prop) for p in main.get_top_picks(league="nfl", days=8, limit=25, game_id=None, db=db)}
check("a role-changed QB is not featured; a steady one is",
      (("mac", "PASSING_YARDS") in got, ("vet", "PASSING_YARDS") in got), (False, True))
picks_proj[("mac", "PASSING_YARDS")] = {**strong(False), "analysis": {"recent_avg": 225.0, "qb_lookback": True}}
got = {(p.player_id, p.prop) for p in main.get_top_picks(league="nfl", days=8, limit=25, game_id=None, db=db)}
check("projected through the lookback: still not featured (calibration on these is ~18 points off)",
      ("mac", "PASSING_YARDS") in got, False)
main.get_nfl_player_projection = orig

db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
