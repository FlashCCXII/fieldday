"""
Memoise repeated database reads for the lifetime of one Session.

WHY

One player's projection summary was 646 queries (Sept 2026 audit, section 1).
It projects 25 markets, and composites re-project their components, so the
same handful of reads - "this player's last ten games", "this team's
abbreviation", "this player's injury designation" - ran dozens of times per
request, each a ~9 ms round trip to Postgres. That's 5.8 s measured, for
numbers that could not change during the request.

WHY THE SESSION, AND NOT A GLOBAL CACHE

The cache lives in `Session.info`, so it has exactly the lifetime of the unit
of work:

  * web requests get a fresh Session from get_db(), so nothing outlives a
    request and nothing can go stale across the Tuesday refresh;
  * the backtest reuses one Session across thousands of projections, and
    every key includes `as_of`, so walk-forward results can't leak between
    dates;
  * there's no TTL to tune and nothing to invalidate.

A process-wide cache would need invalidation hooks that the refresh job (a
different process, on a GitHub runner) has no way to call.

SAFETY

Lists are returned as COPIES, so a caller that sorts or trims its result
can't corrupt the next caller's. The ORM objects inside are shared, and that's
already true without this cache: SQLAlchemy's identity map hands every query
in a session the same instance for the same row.

Set ENABLED = False to bypass the cache entirely. The tests use this to show
that output is identical with and without it.
"""

from functools import wraps

ENABLED = True
_KEY = "_fieldday_request_memo"


def session_memo(fn):
    """Decorate `fn(db, *args, **kwargs)` so repeat calls in one Session are free."""

    @wraps(fn)
    def wrapper(db, *args, **kwargs):
        info = getattr(db, "info", None)
        if not ENABLED or not isinstance(info, dict):
            return fn(db, *args, **kwargs)
        try:
            key = (fn.__module__, fn.__qualname__, args, tuple(sorted(kwargs.items())))
            hash(key)
        except TypeError:
            return fn(db, *args, **kwargs)   # unhashable argument: don't cache

        store = info.setdefault(_KEY, {})
        if key not in store:
            store[key] = fn(db, *args, **kwargs)
        value = store[key]
        return list(value) if isinstance(value, list) else value

    return wrapper


def clear(db) -> None:
    """Drop everything memoised on this session."""
    info = getattr(db, "info", None)
    if isinstance(info, dict):
        info.pop(_KEY, None)


# --- Invalidate on write ------------------------------------------------------
#
# A read memo is only valid while the data under it hasn't changed. Within a
# web request nothing writes stats or injuries and then projects. But a session
# that writes and then reads again - a test fixture, a script, some future
# endpoint - would otherwise get the pre-write answer back, silently. The first
# run of the suite caught exactly that (test_availability changes a player's
# designation and re-projects on the same session).
#
# So the memo is dropped whenever the session flushes, commits or rolls back.
# "Valid until this session writes" is a rule that needs no discipline from
# callers.
from sqlalchemy import event as _event  # noqa: E402
from sqlalchemy.orm import Session as _Session  # noqa: E402


def _on_write(session, *_args):
    clear(session)


for _name in ("after_flush", "after_commit", "after_soft_rollback"):
    _event.listen(_Session, _name, _on_write)
