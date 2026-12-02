"""
At most HEAVY_CONCURRENCY heavy computations at once.

Why (1 Dec 2026): the web service was OOM-killed at 512 MB four times in a
week (Render events, oomKilled). Each Top Picks / home-board computation holds
15-35 MB while it runs, and the app runs sync endpoints on a 40-thread pool.
A user opening a few game pages fires a roster and a Top Picks request per
game at once. Reproduced on the stats snapshot (5 rounds of home, game-page
and Top Picks bursts, 16 at a time):

    no limit                      551 MB, peak 593   (past the 512 MB box)
    limit 2 + MALLOC_ARENA_MAX=2  levels off at 308
    limit 1 + MALLOC_ARENA_MAX=2  levels off at 251  <- default

Production idles ~60 MB above the local run, so ~310 MB in production.
Raise HEAVY_CONCURRENCY only with a bigger instance.

So the heavy paths queue here instead of running side by side. A request
that waited re-checks the cache first (callers pass `recheck`), so a burst of
identical requests computes once. Light endpoints (health, settings, single
projections) never come through here, so they stay fast while a queue forms.

Re-entrant per thread: a heavy computation that calls another heavy path
(the home board builds each league's Top Picks) doesn't wait on itself.
"""
import os
import threading
import time
from contextlib import contextmanager

LIMIT = max(1, int(os.getenv("HEAVY_CONCURRENCY", "1")))
WAIT_SECONDS = float(os.getenv("HEAVY_WAIT_SECONDS", "90"))
_SEM = threading.BoundedSemaphore(LIMIT)
_HELD = threading.local()
# Requests waiting for a slot. Background rebuilds step aside while any are: the
# semaphore isn't first-come-first-served, so a rebuild releasing a slot between
# leagues took it straight back and a game page still waited for the whole board.
_WAITING = 0
_WAITING_LOCK = threading.Lock()


class Busy(Exception):
    """Waited WAIT_SECONDS for a slot and didn't get one."""


@contextmanager
def slot():
    depth = getattr(_HELD, "depth", 0)
    if depth:
        _HELD.depth = depth + 1
        try:
            yield
        finally:
            _HELD.depth -= 1
        return
    global _WAITING
    if getattr(_HELD, "background", False):
        deadline = time.monotonic() + WAIT_SECONDS
        while _WAITING and time.monotonic() < deadline:
            time.sleep(0.05)
        got = _SEM.acquire(timeout=max(0.0, deadline - time.monotonic()))
    else:
        with _WAITING_LOCK:
            _WAITING += 1
        try:
            got = _SEM.acquire(timeout=WAIT_SECONDS)
        finally:
            with _WAITING_LOCK:
                _WAITING -= 1
    if not got:
        raise Busy(f"no heavy slot free after {WAIT_SECONDS:.0f}s")
    _HELD.depth = 1
    try:
        yield
    finally:
        _HELD.depth = 0
        _SEM.release()


def run(compute, recheck=None):
    """compute() inside a slot. recheck() runs after the wait and, if it returns
    something other than None, that's returned instead (another request filled
    the cache while this one queued)."""
    with slot():
        if recheck is not None:
            hit = recheck()
            if hit is not None:
                return hit
        return compute()


# --- stale-while-revalidate ---------------------------------------------------------
# A cached payload past its TTL is still worth showing: the request that finds it
# returns it at once and the rebuild runs here, behind it, on its own thread and
# session. Before (2 Dec 2026), the visitor who found it stale waited for the
# rebuild: ~45 s for the home board once CFB and soccer joined it.
_PENDING: set = set()
_PENDING_LOCK = threading.Lock()


def spawn(target):
    """Start target on a daemon thread. Tests swap this for an inline call or a no-op."""
    threading.Thread(target=target, name="heavy-background", daemon=True).start()


def in_background(name: str, work, hold_slot: bool = True) -> bool:
    """
    work(db) on a background thread with its own session, unless a job with this
    name is already running (False then). hold_slot=False when work takes its own
    slots - the home board takes one per league, so game pages get in between.
    A failure leaves the old copy in place; the next stale read tries again.
    """
    with _PENDING_LOCK:
        if name in _PENDING:
            return False
        _PENDING.add(name)

    def job():
        from database.db_updater import SessionLocal
        _HELD.background = True                     # requests go first (slot())
        db = SessionLocal()
        try:
            if hold_slot:
                with slot():
                    work(db)
            else:
                work(db)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            print(f"⚠️  background {name}: {type(exc).__name__}: {exc}")
        finally:
            db.close()
            _HELD.background = False
            with _PENDING_LOCK:
                _PENDING.discard(name)

    spawn(job)
    return True
