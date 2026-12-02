"""
Computed payloads for the home page and discovery boards, stored in the
database so every web process (and the scheduled jobs that warm them) share
one copy.

Each section has its own TTL, matched to how often its data changes:
    upcoming games   30 min  (schedule refreshes daily; kickoff passes hourly)
    trends           6 h     (posted lines change once a day - warmed by the
                              odds workflow straight after it fetches)
    popular picks    15 min
    public users     60 min
A request finding a fresh row returns it. A stale one is returned too, and
rebuilt in the background (core/heavy.in_background) when the caller says how
(`refresh`), so no visitor waits on a rebuild. Only a missing one is computed
then and stored. A failing compute returns the last stored payload (marked
stale) rather than an error - the page section shows old data, never a 500.
"""
import json
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import Column, DateTime, String, Text

from database.base import Base

TTL = {"upcoming": 30 * 60, "trends": 6 * 3600, "popular": 15 * 60, "users": 60 * 60, "picks": 30 * 60}


class HubCache(Base):
    __tablename__ = "hub_cache"
    key = Column(String, primary_key=True)
    payload = Column(Text, nullable=False)
    computed_at = Column(DateTime(timezone=True), nullable=False)


def _now():
    return datetime.now(timezone.utc)


def _aware(t):
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _age(row) -> float:
    return (_now() - _aware(row.computed_at)).total_seconds()


# The build time travels inside the payload: mark_stale ages `computed_at` by a
# year to force a rebuild, so the column can't say when the copy being served
# was built, and the page's "Updated 4 min ago" read "8760 hr ago" (Dec 2026).
BUILT = "_built_at"


def _out(row, **extra) -> dict:
    data = json.loads(row.payload)
    built = data.pop(BUILT, None) if isinstance(data, dict) else None
    return {**data, "computed_at": built or _aware(row.computed_at).isoformat(), **extra}


def store(db, key: str, value):
    row = db.get(HubCache, key)
    stamped = {**value, BUILT: _now().isoformat()} if isinstance(value, dict) else value
    text = json.dumps(stamped, default=str)
    if row is None:
        row = HubCache(key=key, payload=text, computed_at=_now())
        db.add(row)
    else:
        row.payload, row.computed_at = text, _now()
    db.commit()
    return row


# section -> refresh(db, key): how to rebuild one in the background. Filled by the
# routes (hub/routes.py) so a stale read, and availability changes, can rebuild.
REFRESHERS: dict = {}


def get_or_compute(db, section: str, key: str, compute: Callable[[], dict], ttl: int = None) -> dict:
    ttl = TTL.get(section, 600) if ttl is None else ttl
    full = f"{section}:{key}"
    row = db.get(HubCache, full)
    if row is not None and _age(row) < ttl:
        return _out(row)
    if row is not None and section in REFRESHERS:
        rebuild_soon(section, key, ttl)
        return _out(row, stale=True)

    def fresh():
        # Another request may have computed it while this one queued.
        db.expire_all()
        r = db.get(HubCache, full)
        if r is not None and _age(r) < ttl:
            return "cached", _out(r)
        return None

    # One heavy computation at a time (core/heavy.py: the OOM kills, 1 Dec 2026).
    from core import heavy
    try:
        kind, value = heavy.run(lambda: ("computed", compute()), recheck=fresh)
    except Exception as exc:  # noqa: BLE001 - old data beats an error on the home page
        db.rollback()
        print(f"⚠️  hub {full}: {type(exc).__name__}: {exc}")
        if row is not None:
            return _out(row, stale=True)
        raise
    if kind == "cached":
        return value
    row = store(db, full, value)
    return _out(row)


def rebuild_soon(section: str, key: str, ttl: int = None) -> bool:
    """Rebuild one section in the background (once at a time per key), if it's still stale then."""
    from core import heavy
    refresh = REFRESHERS.get(section)
    if refresh is None:
        return False
    ttl = TTL.get(section, 600) if ttl is None else ttl
    full = f"{section}:{key}"

    def work(db):
        row = db.get(HubCache, full)
        if row is not None and _age(row) < ttl:
            return                                  # another process got there first
        store(db, full, refresh(db, key))
    # The home board takes a slot per league itself (hub/home.top_picks).
    return heavy.in_background(f"hub:{full}", work, hold_slot=section != "picks")


def mark_stale(db, prefix: str) -> int:
    """Age every row under `prefix` past any TTL, keeping the payload to serve meanwhile."""
    from datetime import timedelta
    rows = db.query(HubCache).filter(HubCache.key.like(f"{prefix}%")).all()
    for r in rows:
        r.computed_at = _now() - timedelta(days=365)
    db.commit()
    return len(rows)
