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
from contextlib import contextmanager

LIMIT = max(1, int(os.getenv("HEAVY_CONCURRENCY", "1")))
WAIT_SECONDS = float(os.getenv("HEAVY_WAIT_SECONDS", "90"))
_SEM = threading.BoundedSemaphore(LIMIT)
_HELD = threading.local()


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
    if not _SEM.acquire(timeout=WAIT_SECONDS):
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
