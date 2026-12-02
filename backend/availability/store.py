"""
Ingest a league's injury feed into player_availability (append-only).

    ingest(db, league, entries) -> {"new", "changed", "cleared", "unmatched", "unchanged"}

Matching the source's players to ours:
    nba    ESPN athlete id IS our basketball_players.id (hoopR ids are ESPN's)
    wnba   league_players.ext_id is the ESPN id (gamelines/espn_source.py)
    nhl/mlb/nfl  by name among current players (odds/matching rules: exact
           after normalising, or one unambiguous short first name). A name
           that matches nobody or two players is stored with player_ref NULL
           and counted - never guessed.

When anything changed, the cached cross-sport picks are dropped so the next
request recomputes them with the new statuses (item 27a "event-driven
recompute"). Per-league Top Picks expire on their own short TTL.
"""
from datetime import datetime, timezone
from typing import Dict, List, Optional

from availability.espn import AVAILABLE
from availability.models import PlayerAvailability

# Fields that make a new version when they change.
VERSION_FIELDS = ("status", "label", "detail", "return_date", "reason")


def _now():
    return datetime.now(timezone.utc)


def _name_index(db, league) -> Dict[str, str]:
    from odds import matching
    if league == "nfl":
        from football.models import NFLPlayer
        newest = db.query(NFLPlayer.roster_season).order_by(NFLPlayer.roster_season.desc().nullslast()).first()
        q = db.query(NFLPlayer.id, NFLPlayer.display_name)
        if newest and newest[0] is not None:
            q = q.filter(NFLPlayer.roster_season == newest[0])
        return matching.index_players([(str(i), n) for i, n in q])
    from gamelines.models import LeaguePlayer
    rows = (db.query(LeaguePlayer.id, LeaguePlayer.name)
            .filter(LeaguePlayer.league == league, LeaguePlayer.team_id.isnot(None)))
    return matching.index_players([(str(i), n) for i, n in rows])


def resolver(db, league):
    """source entry -> our player ref (str) or None."""
    from odds import matching
    if league == "nba":
        from basketball.models import Player
        known = {str(i) for (i,) in db.query(Player.id)}
        return lambda e: e["source_id"] if e["source_id"] in known else None
    if league == "wnba":
        from gamelines.models import LeaguePlayer
        by_ext = {str(ext): str(i) for i, ext in db.query(LeaguePlayer.id, LeaguePlayer.ext_id)
                  .filter(LeaguePlayer.league == "wnba")}
        idx = _name_index(db, league)
        return lambda e: by_ext.get(e["source_id"]) or matching.resolve(idx, e["player_name"])
    idx = _name_index(db, league)
    return lambda e: matching.resolve(idx, e["player_name"])


def latest_by_source(db, league) -> Dict[str, PlayerAvailability]:
    from sqlalchemy import func
    newest = (db.query(func.max(PlayerAvailability.id))
              .filter(PlayerAvailability.league == league)
              .group_by(PlayerAvailability.source_id))
    rows = db.query(PlayerAvailability).filter(PlayerAvailability.id.in_(newest))
    return {r.source_id: r for r in rows}


def _differs(row: PlayerAvailability, e: dict) -> bool:
    return any(getattr(row, f) != e.get(f) for f in VERSION_FIELDS)


# A player missing from ONE poll isn't cleared (Dec 2026): ESPN's report drops entries and
# restores them between polls - Maxime Raynaud went Out / Available five times in two days - and
# each flip rewrote his status and, since Out vs ok moves a pick, rebuilt the pick lists. The
# in-app poller clears a player only once he's missing from CLEAR_AFTER_POLLS polls in a row; a
# one-off run (python -m availability.refresh) clears at once, as before. Counted in memory: a
# restart costs one extra poll before a clear, nothing more.
CLEAR_AFTER_POLLS = 2
_MISSING: dict = {}


def ingest(db, league: str, entries: List[dict], now: Optional[datetime] = None, source: str = "espn",
           clear_after: int = 1) -> dict:
    now = now or _now()
    resolve = resolver(db, league)
    latest = latest_by_source(db, league)
    counts = {"new": 0, "changed": 0, "cleared": 0, "unmatched": 0, "unchanged": 0}
    # Changes that can move a pick: out / uncertain / ok (status.classify). ESPN's NFL
    # report adds and drops "Active" players most polls; those never touch a pick, and
    # dropping the cache for them made someone wait on a rebuild every 10 minutes.
    material = 0
    from availability.status import classify
    seen = set()
    for e in entries:
        sid = e["source_id"]
        if sid in seen:
            continue                       # a player listed twice (traded mid-report): first wins
        seen.add(sid)
        _MISSING.pop((league, sid), None)
        prev = latest.get(sid)
        ref = None
        if prev is not None and not prev.cleared and not _differs(prev, e):
            # Same status. Only write again if he can now be matched (his
            # roster loaded after the first report).
            ref = resolve(e) if prev.player_ref is None else None
            if ref is None:
                counts["unchanged"] += 1
                continue
        ref = ref or resolve(e)
        if ref is None:
            counts["unmatched"] += 1
        counts["new" if prev is None or prev.cleared else "changed"] += 1
        before = classify(None if prev is None or prev.cleared else prev.label)
        material += ref is not None and classify(e.get("label")) != before
        db.add(PlayerAvailability(league=league, player_ref=ref, source=source, source_id=sid,
                                  player_name=e.get("player_name"), team=e.get("team"), status=e["status"],
                                  label=e.get("label"), reason=e.get("reason"), detail=e.get("detail"),
                                  comment=e.get("comment"), return_date=e.get("return_date"),
                                  reported_at=e.get("reported_at") or now, fetched_at=now, cleared=False))
    for sid, prev in latest.items():
        if sid in seen or prev.cleared:
            continue
        misses = _MISSING.get((league, sid), 0) + 1
        if misses < clear_after:
            _MISSING[(league, sid)] = misses          # gone from this poll only: wait for the next
            continue
        _MISSING.pop((league, sid), None)
        # Off the report: he's available again. A version of its own, so the
        # history shows when the status ended.
        db.add(PlayerAvailability(league=league, player_ref=prev.player_ref, source=source, source_id=sid,
                                  player_name=prev.player_name, team=prev.team, status=AVAILABLE,
                                  label="Available", reason=None, detail=None, comment=None, return_date=None,
                                  reported_at=now, fetched_at=now, cleared=True))
        counts["cleared"] += 1
        material += prev.player_ref is not None and classify(prev.label) != "ok"
    db.commit()
    if material:
        invalidate(db)
    return counts


def invalidate(db):
    """
    Cached pick lists after a status change that can move a pick: the home board is
    marked stale and rebuilt in the background now (its old copy is served for the
    minute that takes), and this process's per-league lists are dropped.
    """
    try:
        from hub import cache
        cache.mark_stale(db, "picks:")
        cache.rebuild_soon("picks", "all")
    except Exception as exc:  # noqa: BLE001 - a stale cache is not worth failing an ingest over
        db.rollback()
        print(f"⚠️  availability: couldn't refresh cached picks: {type(exc).__name__}: {exc}")
    try:
        import main
        main._TOP_PICKS_CACHE.clear()       # same process (the in-app poller)
    except Exception:  # noqa: BLE001
        pass


def refresh(db, leagues=None, fetch=None, log=print, clear_after: int = 1) -> dict:
    """Fetch and ingest every supported live league. One league failing never stops the rest."""
    from availability import espn
    from core import leagues as registry
    fetch = fetch or espn.fetch
    wanted = leagues or [lg for lg in espn.PATHS if registry.is_live(lg)]
    out = {}
    for lg in wanted:
        try:
            out[lg] = ingest(db, lg, fetch(lg), clear_after=clear_after)
            log(f"  availability {lg}: {out[lg]}")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            out[lg] = {"error": f"{type(exc).__name__}: {exc}"}
            log(f"⚠️  availability {lg}: {out[lg]['error']}")
    return out
