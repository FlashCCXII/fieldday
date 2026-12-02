"""
NBA query budget (basketball/projection_engine.py).

Top Picks projects ~11 markets per player and composites re-project their
parts. Until Dec 2026 the NBA engine re-read the player's recent games and his
games against the opponent for every one of them: 5,283 queries for one slate,
18 s cold in production. Both reads are now memoised per session, like the NFL
engine's (tests/test_query_budget.py). This keeps it that way, and checks the
numbers are identical with the memo on and off.
"""
import os
import random
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import core.request_cache as rc  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team, TeamGameStats  # noqa: E402
from basketball.projection_engine import get_player_projection  # noqa: E402
from database.base import Base  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
db.add_all([Team(id=1, full_name="Home Team", abbreviation="HOM"), Team(id=2, full_name="Away Team", abbreviation="AWY"),
            Player(id=10, full_name="Big Man", team_id=1, position="C")])
rng = random.Random(0)
start = date(2026, 10, 20)
for i in range(20):
    gid = 100 + i
    home = i % 2 == 0
    db.add(Game(id=gid, game_date=start + timedelta(days=2 * i), home_team_id=1 if home else 2,
                away_team_id=2 if home else 1, home_team_score=110, away_team_score=104))
    db.add(PlayerGameStats(player_id=10, game_id=gid, team_id=1, is_home=home, minutes_played=30 + rng.randint(-4, 4),
                           points=rng.randint(8, 24), rebounds=rng.randint(4, 12), assists=rng.randint(0, 5),
                           steals=rng.randint(0, 2), blocks=rng.randint(0, 3), turnovers=rng.randint(0, 3),
                           field_goals_attempted=12, three_pointers_made=rng.randint(0, 2)))
    for tid in (1, 2):
        db.add(TeamGameStats(team_id=tid, game_id=gid, is_home=(tid == 1) == home, points=110, opponent_points=104,
                             assists=25, rebounds=44, blocks=5, steals=7, field_goals_attempted=88, field_goals_made=40))
db.commit()

queries = [0]
event.listen(engine, "before_cursor_execute", lambda *a, **k: queries.__setitem__(0, queries[0] + 1))
MARKETS = ["pts", "reb", "ast", "stl", "blk", "tov", "3pm", "pra", "pr", "pa", "ra"]


def project_all(session):
    rc.clear(session)
    queries[0] = 0
    out = {m: get_player_projection(session, 10, 2, m, True) for m in MARKETS}
    return out, queries[0]


on, q_on = project_all(db)
print(f"11 markets for one player: {q_on} queries")
check("11 markets for one player stay within budget (was ~2 reads per market, ~60 queries)", q_on <= 25, True)
rc.ENABLED = False
try:
    off, q_off = project_all(db)
finally:
    rc.ENABLED = True
check("the memo saves most of the reads", q_off > 2 * q_on, True)
strip = lambda d: {m: {k: v for k, v in r.items() if k != "breakdown"} if isinstance(r, dict) else r  # noqa: E731
                   for m, r in d.items()}
check("identical projections with the memo on and off", strip(on), strip(off))
check("every market projects", all("error" not in r for r in on.values()), True)
db.close()

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
