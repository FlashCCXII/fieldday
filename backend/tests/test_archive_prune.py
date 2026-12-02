"""history/archive.prune: superseded snapshots of settled, older games go; what anything reads stays."""
import os
import sys
import types
from datetime import datetime, timedelta

DB = "/tmp/fieldday_archive_prune.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402,F401  (registers every model)
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from history import archive  # noqa: E402
from history.models import ProjectionSnapshot as S  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


NOW = datetime(2026, 12, 2, 12, 0)
OLD_KICK = NOW - timedelta(days=20)
NEW_KICK = NOW - timedelta(days=3)


def snap(rid, game, player, at, kickoff, line_source="recent", settled=True, top=False, kind="live", market="PTS"):
    return S(id=rid, league="nba", game_id=game, player_id=player, market=market, projected=20.0, sd=5.0,
             line=19.5, line_source=line_source, generated_at=at, kickoff_at=kickoff, kind=kind, top_pick=top,
             settled_at=NOW - timedelta(days=1) if settled else None, actual=21.0 if settled else None)


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([
    # an old, settled game: four snapshots of one player-market
    snap(1, 10, "p1", OLD_KICK - timedelta(days=2), OLD_KICK),                       # superseded -> pruned
    snap(2, 10, "p1", OLD_KICK - timedelta(days=1), OLD_KICK, "posted:prizepicks"),  # last with a posted line -> kept
    snap(3, 10, "p1", OLD_KICK - timedelta(hours=3), OLD_KICK, top=True),            # a featured pick -> kept
    snap(4, 10, "p1", OLD_KICK - timedelta(hours=1), OLD_KICK),                      # last before kickoff -> kept
    # same game, another market: one snapshot, which is the last
    snap(5, 10, "p1", OLD_KICK - timedelta(days=1), OLD_KICK, market="REB"),
    # an old game not settled yet: untouched
    snap(6, 11, "p2", OLD_KICK - timedelta(days=2), OLD_KICK, settled=False),
    snap(7, 11, "p2", OLD_KICK - timedelta(hours=1), OLD_KICK, settled=False),
    # a recent game: untouched however many snapshots it has
    snap(8, 12, "p3", NEW_KICK - timedelta(days=2), NEW_KICK),
    snap(9, 12, "p3", NEW_KICK - timedelta(hours=1), NEW_KICK),
    # a reconstructed row: never touched
    snap(10, 13, "p4", OLD_KICK - timedelta(days=2), OLD_KICK, kind="reconstructed"),
    snap(11, 13, "p4", OLD_KICK - timedelta(hours=1), OLD_KICK, kind="reconstructed"),
])
db.commit()

dry = archive.prune(db, now=NOW, log=lambda *_: None)
check("a dry run counts and deletes nothing", (dry["prunable"], dry["deleted"], db.query(S).count()), (1, 0, 11))
done = archive.prune(db, now=NOW, apply=True, log=lambda *_: None)
left = sorted(i for (i,) in db.query(S.id))
check("only the superseded snapshot of the settled, older game goes", (done["deleted"], left),
      (1, [2, 3, 4, 5, 6, 7, 8, 9, 10, 11]))
check("what Past weeks reads (last before kickoff) is still there", db.get(S, 4) is not None, True)
check("...and the line-pull test's (last with a posted line)", db.get(S, 2) is not None, True)
check("...and the featured pick", db.get(S, 3) is not None, True)
check("running it again finds nothing", archive.prune(db, now=NOW, apply=True, log=lambda *_: None)["deleted"], 0)
check("a shorter window reaches the recent game too",
      archive.prune(db, days=1, now=NOW, log=lambda *_: None)["prunable"], 1)
db.close()

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
