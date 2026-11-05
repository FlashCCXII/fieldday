"""The stats snapshot (database/snapshot.py): only allowlisted tables leave, every table is classified."""
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timezone

SRC = "/tmp/fieldday_snap_src.db"
OUT = "/tmp/fieldday_snap_out/fieldday.sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{SRC}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (SRC, OUT):
    if os.path.exists(p):
        os.remove(p)

import main  # noqa: E402,F401 - every model registered, as in production
from database import snapshot  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


tables = set(Base.metadata.tables)
check("every app table is classified (a new table must be put on INCLUDE or EXCLUDE)",
      sorted(tables - set(snapshot.INCLUDE) - set(snapshot.EXCLUDE)), [])
check("no table on both lists", sorted(set(snapshot.INCLUDE) & set(snapshot.EXCLUDE)), [])
check("user data is excluded", all(t in snapshot.EXCLUDE for t in ("users", "bets", "subscriptions", "follows")), True)

Base.metadata.create_all(engine)
from basketball.models import Game, PlayerGameStats, Player, Team  # noqa: E402
from core.models import User  # noqa: E402
from hub.cache import HubCache  # noqa: E402

db = SessionLocal()
now = datetime.now(timezone.utc)
db.add(User(id=1, email="someone@example.com", hashed_password="x"))
db.add_all([Team(id=1, full_name="A", abbreviation="AAA"), Team(id=2, full_name="B", abbreviation="BBB"),
            Player(id=10, full_name="P10")])
db.add(Game(id=1, game_date=date(2025, 11, 1), home_team_id=1, away_team_id=2, home_team_score=100,
            away_team_score=90, season_type=2))
db.add(PlayerGameStats(player_id=10, game_id=1, team_id=1, minutes_played=30, points=20))
db.add_all([HubCache(key="frozen:nfl_tiered", payload="{}", computed_at=now),
            HubCache(key="marker:nfl_injury_safety_v2", payload="1", computed_at=now),
            HubCache(key="picks:nba:today", payload="[]", computed_at=now)])
from history.models import ProjectionSnapshot  # noqa: E402
db.add(ProjectionSnapshot(league="nfl", game_id=99, player_id="WR2", market="RECEPTIONS", projected=3.6,
                          generated_at=datetime(2026, 11, 8, 16), kind="live",
                          adjustments={"injury": "Q", "shadow_tiered": {"off": [3.6, 1.5], "on": [4.1, 1.5], "factor": 1.14,
                                                                        "phase": "new", "absent": [{"tier": "WR1"}]}}))
db.add(ProjectionSnapshot(league="nba", game_id=7, player_id="11", market="pts", projected=15.0,
                          generated_at=datetime(2026, 11, 8, 22), kind="live",
                          adjustments={"shadow_calibrated": {"off": [15.0, 6.0], "on": [16.1, 6.0], "factor": 1.07, "w": 0.95,
                                                             "phase": "new", "absent": [{"player_id": "10"}]}}))
db.commit()
db.close()

logs = []
counts = snapshot.export(f"sqlite:///{SRC}", OUT, log=logs.append)
con = sqlite3.connect(OUT)
got = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
check("only included tables (+ the meta table) in the file", sorted(got - set(snapshot.INCLUDE)), [snapshot.META_TABLE])
check("no user tables at all", sorted(got & set(snapshot.EXCLUDE)), [])
check("rows copied", (counts["basketball_player_game_stats"], con.execute("select points from basketball_player_game_stats").fetchone()[0]),
      (1, 20))
check("hub_cache: frozen sets and markers only, no cached pages",
      sorted(r[0] for r in con.execute("select key from hub_cache")), ["frozen:nfl_tiered", "marker:nfl_injury_safety_v2"])
adj = json.loads(con.execute("select adjustments from projection_snapshots where league='nfl'").fetchone()[0])
check("shadow test stays blind: the tiered projection never leaves the database",
      (sorted(adj["shadow_tiered"]), adj["injury"]), (["absent", "off", "phase"], "Q"))
nba = json.loads(con.execute("select adjustments from projection_snapshots where league='nba'").fetchone()[0])
check("NBA shadow test stays blind too: the calibrated projection never leaves the database",
      sorted(nba["shadow_calibrated"]), ["absent", "off", "phase", "w"])
meta = json.loads(con.execute(f"select tables from {snapshot.META_TABLE}").fetchone()[0])
check("meta records what was exported", meta["basketball_games"], 1)
check("indexes come along (fast study queries)",
      bool(con.execute("select count(*) from sqlite_master where type='index' and tbl_name='basketball_player_game_stats'").fetchone()[0]), True)
con.close()
check("written atomically: no .part left", os.path.exists(OUT + ".part"), False)
check("no connection string in the log", any("sqlite:///" in line for line in logs), False)

# The analysis code runs on the snapshot unchanged.
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from analysis import nba_rate_study as rs  # noqa: E402

snap_db = sessionmaker(bind=create_engine(f"sqlite:///{OUT}"))()
check("a study reads the snapshot", [g["game"] for g in rs.load(snap_db)[1]], [1])
snap_db.close()

counts2 = snapshot.export(f"sqlite:///{SRC}", OUT, skip={"prop_lines"}, log=lambda *_: None)
check("re-export replaces the file; --skip leaves a table out", ("prop_lines" in counts2, counts2["basketball_games"]), (False, 1))

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
for p in (SRC, OUT):
    if os.path.exists(p):
        os.remove(p)
sys.exit(1 if FAIL else 0)
