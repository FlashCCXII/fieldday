"""Minimum games (core/experience.py): rookies with a game or two stay out of Top Picks / POTD / Playbook."""
import os
import sys
import types
from dataclasses import dataclass

os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from database.base import Base  # noqa: E402
import basketball.models as bm  # noqa: E402
import football.models as fm  # noqa: E402
import gamelines.models as gm  # noqa: E402
from core import experience  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


@dataclass
class C:
    player_id: object


eng = create_engine("sqlite://")
Base.metadata.create_all(eng)
db = sessionmaker(bind=eng)()
db.add_all([bm.PlayerGameStats(player_id=1, game_id=g, minutes_played=24) for g in range(6)])   # veteran
db.add_all([bm.PlayerGameStats(player_id=2, game_id=g, minutes_played=30) for g in range(2)])   # rookie
db.add_all([bm.PlayerGameStats(player_id=3, game_id=g, minutes_played=0) for g in range(9)])    # DNPs only
db.add_all([fm.NFLPlayerGameStats(player_id="00-A", game_id=g) for g in range(5)])
db.add_all([gm.LeaguePlayerGameStat(league="nhl", game_id=g, player_id=9, team_id=1, stats={}) for g in range(4)])
db.commit()

keep = lambda lg, ids: [c.player_id for c in experience.drop_new_players(db, lg, [C(i) for i in ids])]  # noqa: E731
check("NBA: 6 games kept, 2-game rookie and DNP-only dropped", keep("nba", [1, 2, 3]), [1])
check("NFL: exactly 5 games is enough", keep("nfl", ["00-A", "00-B"]), ["00-A"])
check("NHL (gamelines): 4 games is not", keep("nhl", [9]), [])
os.environ["TOP_PICKS_MIN_GAMES"] = "0"
check("TOP_PICKS_MIN_GAMES=0 turns it off", keep("nba", [1, 2, 3]), [1, 2, 3])
os.environ.pop("TOP_PICKS_MIN_GAMES")
check("an unknown league drops nothing", keep("xyz", [1]), [1])
check("annotate adds counts", [p["games_played"] for p in experience.annotate(db, [{"league": "nba", "player_id": 2}])], [2])

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
