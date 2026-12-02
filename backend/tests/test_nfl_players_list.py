"""GET /nfl/players: only the positions with player props (it sent every player we hold - 540 KB)."""
import os
import sys
import types

DB = "/tmp/fieldday_nfl_players_list.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from football.models import NFLPlayer, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add(NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"))
POSITIONS = ["QB", "RB", "FB", "WR", "TE", "K", "OL", "DB", "DL", "LB", "P"]
for i, pos in enumerate(POSITIONS):
    db.add(NFLPlayer(id=f"p{i}", display_name=f"Player {pos}", position=pos, team_abbr="KC"))
db.commit()
db.close()
got = sorted(p["position"] for p in TestClient(main.app).get("/nfl/players").json())
check("only positions with player props", got, sorted(p for p in POSITIONS if p in main.NFL_PROP_POSITIONS))
check("no linemen or defenders", any(p in got for p in ("OL", "DB", "DL", "LB")), False)
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
