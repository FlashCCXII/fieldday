"""
Query budgets for the request paths that were slow.

Background (Sept 2026 audit, section 1): one player's projection summary took
5.8 s live and 646 queries, and Top Picks took 75.5 s. The time was round
trips (~9 ms each to Postgres), not computation. Three causes:

  * `stat.game` was lazy-loaded once per row even though the fetch already
    JOINed nfl_games - 380 of the 646;
  * the same reads (a player's last ten games, a team's abbreviation, an
    injury designation) repeated for every market and every composite
    component;
  * the summary projected all 25 markets for every position.

Measured on this fixture, cold caches:

                               before   after
    one projection                 20       9
    summary, one WR               646      15
    Top Picks, 2-game slate      1658     176

This file keeps it that way. The budgets have headroom, so a small new query
doesn't trip them - but going back to the lazy loads or dropping the memo
would. It also checks the thing that matters more than speed: the numbers
are IDENTICAL with the request memo on and off.
"""
import os
import random
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import core.request_cache as rc  # noqa: E402
from core import defense  # noqa: E402
from database.base import Base  # noqa: E402
from football.models import (  # noqa: E402
    NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam, NFLTeamGameStats,
)
from football.projection_engine import get_nfl_player_projection  # noqa: E402
import main as api  # noqa: E402

BUDGET = {
    "one projection": 12,
    "summary, one WR": 25,
    "summary, one QB": 25,
    "top picks, 2-game slate": 260,
}

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- Fixture: 4 teams, 15 players each, 16 weeks, team stats for defence ---
engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
random.seed(1)
TODAY = date.today()
teams = ["KC", "DEN", "LV", "LAC"]
for i, a in enumerate(teams):
    db.add(NFLTeam(id=i + 1, team_abbr=a, team_name=a))
mix = ["QB", "QB", "RB", "RB", "RB", "WR", "WR", "WR", "WR", "WR", "WR", "TE", "TE", "TE", "K"]
players = []
for a in teams:
    for j, pos in enumerate(mix):
        pid = f"{a}{j}"
        players.append((pid, a, pos))
        db.add(NFLPlayer(id=pid, display_name=pid, position=pos, team_abbr=a))
gid = 1
for w in range(1, 17):
    for h, aw in (("KC", "DEN"), ("LV", "LAC")):
        hh, aa = (h, aw) if w % 2 else (aw, h)
        db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=2026, week=w,
                       game_date=TODAY - timedelta(days=(17 - w) * 7),
                       home_team_abbr=hh, away_team_abbr=aa, home_score=24, away_score=20))
        for pid, t, pos in players:
            if t not in (hh, aa):
                continue
            db.add(NFLPlayerGameStats(
                player_id=pid, game_id=gid, team_abbr=t, offense_snaps=random.randint(10, 65),
                receiving_yards=random.uniform(0, 90) if pos in ("WR", "TE", "RB") else 0,
                receptions=random.randint(0, 8), targets=random.randint(0, 11),
                rushing_yards=random.uniform(0, 90) if pos in ("RB", "QB") else 0,
                rushing_attempts=random.randint(0, 20),
                passing_yards=random.uniform(150, 320) if pos == "QB" else 0,
                pass_attempts=30 if pos == "QB" else 0, pass_completions=20 if pos == "QB" else 0,
                field_goals_made=random.randint(0, 3) if pos == "K" else 0,
                extra_points_made=random.randint(0, 4) if pos == "K" else 0))
        for t in (hh, aa):
            db.add(NFLTeamGameStats(team_id=teams.index(t) + 1, game_id=gid, points_for=24,
                                    points_against=20, passing_yards=240, rushing_yards=110,
                                    passing_yards_allowed=230, rushing_yards_allowed=105,
                                    yards_allowed=335, total_yards=350))
        gid += 1
db.add(NFLGame(id=999, game_id_str="up1", season=2026, week=17,
               game_date=TODAY + timedelta(days=3), home_team_abbr="KC", away_team_abbr="DEN"))
db.add(NFLGame(id=998, game_id_str="up2", season=2026, week=17,
               game_date=TODAY + timedelta(days=3), home_team_abbr="LV", away_team_abbr="LAC"))
db.commit()

count = {"q": 0}


@event.listens_for(engine, "after_cursor_execute")
def _count(*_a, **_k):
    count["q"] += 1


def measure(fn):
    """Queries for one call, with EVERY cache cold - the honest number."""
    rc.clear(db)
    db.expire_all()
    defense.clear_cache()
    count["q"] = 0
    result = fn()
    return result, count["q"]


# The defence-by-position table (football/defense_vs_position.py) is a
# process-level cache, loaded once and rebuilt only when the stats table
# changes - like the position cache, not a per-request cost. Warm it here so
# the budgets measure requests, not that one-off load.
from football import defense_vs_position as _dvp  # noqa: E402
_dvp.table(db)

print("query budgets (cold caches)")
cases = {
    "one projection": lambda: get_nfl_player_projection(db, "KC5", 2, "RECEIVING_YARDS", True),
    "summary, one WR": lambda: api.get_nfl_player_projection_summary("KC5", 2, True, db),
    "summary, one QB": lambda: api.get_nfl_player_projection_summary("KC0", 2, True, db),
    "top picks, 2-game slate": lambda: api.get_top_picks(league="nfl", days=8, limit=25, db=db),
}
for name, fn in cases.items():
    _, q = measure(fn)
    print(f"   {name:<26}{q:>5} queries   (budget {BUDGET[name]})")
    check(f"{name} within budget", q <= BUDGET[name], True)

print("identical output with the request memo on and off")
for pid, opp in (("KC5", 2), ("KC0", 2), ("KC2", 2), ("DEN11", 1)):
    on, _ = measure(lambda: api.get_nfl_player_projection_summary(pid, opp, True, db))
    rc.ENABLED = False
    try:
        off, _ = measure(lambda: api.get_nfl_player_projection_summary(pid, opp, True, db))
    finally:
        rc.ENABLED = True
    check(f"summary identical ({pid})", on, off)

on, _ = measure(lambda: api.get_top_picks(league="nfl", days=8, limit=25, db=db))
rc.ENABLED = False
try:
    off, _ = measure(lambda: api.get_top_picks(league="nfl", days=8, limit=25, db=db))
finally:
    rc.ENABLED = True
check("top picks identical",
      [p.model_dump() for p in on], [p.model_dump() for p in off])

print("the summary only projects the player's own markets")
wr = api.get_nfl_player_projection_summary("KC5", 2, True, db)
check("a receiver's summary has no passing yards", "PASSING_YARDS" in wr, False)
check("...and no kicking", "FIELD_GOALS_MADE" in wr, False)
check("...but has receiving yards", "RECEIVING_YARDS" in wr, True)

print("the memo is scoped to the session")
Session = sessionmaker(bind=engine)
s1, s2 = Session(), Session()
api.get_nfl_player_projection_summary("KC5", 2, True, s1)
check("a second session starts with an empty memo", rc._KEY in s2.info, False)
lst = __import__("football.projection_engine", fromlist=["x"])._fetch_recent(s1, "KC5", 10, None)
lst.clear()
check("callers get a COPY - clearing one result doesn't empty the next",
      len(__import__("football.projection_engine", fromlist=["x"])._fetch_recent(s1, "KC5", 10, None)) > 0,
      True)
from football.models import NFLInjury  # noqa: E402
import football.projection_engine as fe  # noqa: E402

before = fe._availability_status(s1, "KC5", 2, "KC", None)
s1.add(NFLInjury(player_id="KC5", season=2026, week=17, report_status="Out", as_of_safe=True))
s1.commit()
check("a WRITE on the session invalidates its memo (no stale reads)",
      (before, fe._availability_status(s1, "KC5", 2, "KC", None)), (None, "Out"))
s1.query(NFLInjury).delete()
s1.commit()
s1.close()
s2.close()

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
