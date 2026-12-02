"""core/heavy.py: heavy computations queue instead of running side by side (the OOM kills, 1 Dec 2026)."""
import os
import sys
import threading
import time

DB = "/tmp/fieldday_heavy.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from core import heavy  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


check("one at a time by default", heavy.LIMIT, 1)

# --- at most LIMIT run at once ----------------------------------------------------------------
running, peak, lock = [0], [0], threading.Lock()


def work():
    with lock:
        running[0] += 1
        peak[0] = max(peak[0], running[0])
    time.sleep(0.05)
    with lock:
        running[0] -= 1
    return "done"


threads = [threading.Thread(target=lambda: heavy.run(work)) for _ in range(6)]
[t.start() for t in threads]
[t.join() for t in threads]
check("six concurrent heavy requests never overlap", peak[0], 1)

# --- a burst of identical requests computes once ------------------------------------------------
cache, calls = {}, []


def compute():
    calls.append(1)
    time.sleep(0.05)
    cache["k"] = "picks"
    return "picks"


results = []
threads = [threading.Thread(target=lambda: results.append(heavy.run(compute, recheck=lambda: cache.get("k"))))
           for _ in range(5)]
[t.start() for t in threads]
[t.join() for t in threads]
check("identical burst: one computation, every caller gets the result", (len(calls), results), (1, ["picks"] * 5))

# --- re-entrant: a heavy path that calls another doesn't wait on itself --------------------------
done = []
t = threading.Thread(target=lambda: done.append(heavy.run(lambda: heavy.run(lambda: "inner"))))
t.start()
t.join(2)
check("nested heavy calls in one thread don't deadlock", done, ["inner"])

# --- waiting too long: Busy, which the app turns into a 503 -------------------------------------
heavy.WAIT_SECONDS = 0.1
hold = threading.Event()
release = threading.Event()


def holder():
    with heavy.slot():
        hold.set()
        release.wait(60)        # until the test releases it: `import main` below can take seconds under load


th = threading.Thread(target=holder)
th.start()
hold.wait(2)
try:
    heavy.run(lambda: "x")
    busy = False
except heavy.Busy:
    busy = True
check("no slot within the wait: Busy", busy, True)

import main  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

Base.metadata.create_all(engine)
r = TestClient(main.app).get("/top-picks?league=nba&days=3&limit=5")
check("the route answers 503 'busy', not a 500", (r.status_code, "Busy" in r.text), (503, True))
release.set()
th.join(10)
heavy.WAIT_SECONDS = 90
r = TestClient(main.app).get("/top-picks?league=nba&days=3&limit=5")
check("slot free again: the route works", r.status_code, 200)

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
