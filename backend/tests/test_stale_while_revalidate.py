"""Stale-while-revalidate (core/heavy.in_background): a stale cache is served at once and rebuilt behind the request."""
import json
import os
import sys
import types
from datetime import datetime, timedelta, timezone

DB = "/tmp/fieldday_swr.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from core import heavy  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from hub import cache  # noqa: E402
from hub.cache import HubCache  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


queued = []
heavy.spawn = queued.append            # run them by hand below
Base.metadata.create_all(engine)
db = SessionLocal()

# --- the hub cache ------------------------------------------------------------------------------------
calls = []
cache.REFRESHERS["picks"] = lambda s, key: calls.append(key) or {"picks": ["new"]}
db.add(HubCache(key="picks:all", payload=json.dumps({"picks": ["old"]}),
                computed_at=datetime.now(timezone.utc) - timedelta(hours=2)))
db.commit()
out = cache.get_or_compute(db, "picks", "all", lambda: (_ for _ in ()).throw(AssertionError("computed inline")))
check("stale: the old copy comes back at once, marked stale", (out["picks"], out.get("stale")), (["old"], True))
check("...and one rebuild is queued, not run in the request", (len(queued), calls), (1, []))
cache.get_or_compute(db, "picks", "all", lambda: {"picks": ["x"]})
check("a second stale read while it's queued doesn't queue another", len(queued), 1)
queued.pop()()
db.expire_all()
check("the rebuild stores the new copy", json.loads(db.get(HubCache, "picks:all").payload)["picks"], ["new"])
check("the next read is fresh", cache.get_or_compute(db, "picks", "all", lambda: {"picks": ["x"]})["picks"], ["new"])
check("a missing row is still computed in the request",
      cache.get_or_compute(db, "upcoming", "all", lambda: {"games": [1]})["games"], [1])
built = cache.get_or_compute(db, "picks", "all", lambda: {"picks": ["x"]})["computed_at"]
check("mark_stale keeps the payload", (cache.mark_stale(db, "picks:"), json.loads(db.get(HubCache, "picks:all").payload)["picks"]),
      (1, ["new"]))
stale = cache.get_or_compute(db, "picks", "all", lambda: {"picks": ["x"]})
check("...and a stale copy still says when it was built, not a year ago", (stale["computed_at"], stale.get("stale")), (built, True))
check("...and the stamp isn't in the payload served", "_built_at" in stale, False)
queued.pop()()                         # the rebuild that stale read queued
db.expire_all()
cache.REFRESHERS["picks"] = lambda s, key: (_ for _ in ()).throw(RuntimeError("feed down"))
cache.rebuild_soon("picks", "all")
queued.pop()()
db.expire_all()
check("a failed rebuild leaves the old copy", json.loads(db.get(HubCache, "picks:all").payload)["picks"], ["new"])
check("...and a later one can run", cache.rebuild_soon("picks", "all"), True)
queued.clear()

# --- the per-league /top-picks route -------------------------------------------------------------------
from core import clock  # noqa: E402

real = main.get_top_picks
computed = []
main.get_top_picks = lambda league, days, limit, game_id, db: (computed.append((league, days, limit))
                                                               or [f"{league}-{len(computed)}-{i}" for i in range(limit)])
key = ("nhl", 8, main.TOP_PICKS_MAX_LIMIT, clock.sports_today().isoformat(), None)
main._TOP_PICKS_CACHE.clear()
first = main.top_picks_route(league="nhl", days=8, limit=25, game_id=None, db=db)
check("first visit computes the longest list and serves the slice asked for",
      (len(first), first[0], computed, queued), (25, "nhl-1-0", [("nhl", 8, main.TOP_PICKS_MAX_LIMIT)], []))
check("other limits and windows up to 8 days share it (no new computation)",
      ([len(main.top_picks_route(league="nhl", days=d, limit=n, game_id=None, db=db)) for d, n in ((3, 5), (8, 100), (1, 12))],
       len(computed)), ([5, 100, 12], 1))
check("a longer window is its own (one) list", (main.top_picks_route(league="nhl", days=21, limit=10, game_id=None, db=db)[0],
                                               computed[-1][1]), ("nhl-2-0", 30))
computed[:] = computed[:1]
main._TOP_PICKS_CACHE[key] = (main._TOP_PICKS_CACHE[key][0] - 10_000, main._TOP_PICKS_CACHE[key][1])
check("past its TTL: served at once, rebuild queued",
      (main.top_picks_route(league="nhl", days=8, limit=25, game_id=None, db=db)[0], len(queued), len(computed)),
      ("nhl-1-0", 1, 1))
queued.pop()()
check("the rebuild replaces it", main.top_picks_route(league="nhl", days=8, limit=25, game_id=None, db=db)[0], "nhl-2-0")
from starlette.responses import Response as _Resp  # noqa: E402
r = _Resp()
main.top_picks_route(league="nhl", days=8, limit=25, game_id=None, db=db, response=r)
check("the response says when its list was built", r.headers.get("x-computed-at", "")[:4], str(clock.sports_today().year)[:4])

# --- warming (the in-app poller calls this after every injury check) ------------------------------------
from core import leagues  # noqa: E402

main._TOP_PICKS_CACHE.clear()
queued.clear()
computed.clear()
sports = [lg.id for lg in leagues.live() if lg.has_player_markets]
check("every live sport's slate list is queued when missing", main.warm_top_picks(), len(sports))
check("...and queuing again while they're pending adds nothing", main.warm_top_picks(), 0)
for job in list(queued):
    job()
queued.clear()
check("the builds fill the same entries the route reads",
      main.top_picks_route(league="nba", days=8, limit=3, game_id=None, db=db)[0].startswith("nba-"), True)
check("fresh lists aren't rebuilt", (main.warm_top_picks(), len(computed)), (0, len(sports)))
main.get_top_picks = real
db.close()

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
