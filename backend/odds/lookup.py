"""Read side: the posted lines for one player + market, for the screens and bet snapshots."""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from odds import markets as mk
from odds.models import PropLine

# A line older than this is from a previous slate or a stale fetch; not shown.
MAX_AGE = timedelta(hours=48)


def _upcoming_game_ids(db, league):
    from core import clock
    today = clock.sports_today()
    if league == "nfl":
        from football.models import NFLGame as G
        rows = db.query(G.id, G.game_date, G.kickoff_time).filter(G.game_date >= today, G.home_score.is_(None)).all()
        starts = {r.id: clock.start_utc(r.game_date, r.kickoff_time) for r in rows}
    elif league == "nba":
        from basketball.models import Game as G
        rows = db.query(G.id, G.game_date, G.start_time).filter(G.game_date >= today, G.home_team_score.is_(None)).all()
        starts = {r.id: r.start_time for r in rows}
    else:
        return {}
    return starts


def lines_for(db, league: str, subject_ref, market: str, now: Optional[datetime] = None) -> List[dict]:
    """
    Posted lines for this player's NEXT game in this market, preferred book
    first. Empty when nothing posted, the lines are stale, or that game has
    started (a pre-game line isn't the line any more).
    """
    league = (league or "").lower()
    now = now or datetime.now(timezone.utc)
    rows = (db.query(PropLine).filter(PropLine.league == league, PropLine.subject_ref == str(subject_ref),
                                      PropLine.market.in_([market, (market or "").upper(), (market or "").lower()]))
            .all())
    if not rows:
        return []
    starts = _upcoming_game_ids(db, league)
    fresh = []
    for r in rows:
        try:
            gid = int(r.game_ref)
        except ValueError:
            continue
        if gid not in starts:
            continue
        kick = starts[gid]
        if kick is not None and kick.tzinfo is None:
            kick = kick.replace(tzinfo=timezone.utc)
        if kick is not None and now >= kick:
            continue
        fetched = r.fetched_at if r.fetched_at.tzinfo else r.fetched_at.replace(tzinfo=timezone.utc)
        if now - fetched > MAX_AGE:
            continue
        fresh.append((gid, r))
    if not fresh:
        return []
    next_game = min(fresh, key=lambda x: (starts[x[0]] or now, x[0]))[0]
    pref = {b: i for i, b in enumerate(mk.BOOK_PREFERENCE)}
    chosen = sorted((r for g, r in fresh if g == next_game), key=lambda r: (pref.get(r.book, 99), r.book))
    return [{
        "book": r.book, "book_name": mk.BOOK_NAMES.get(r.book, r.book), "line": r.line,
        "over_price": r.over_price, "under_price": r.under_price,
        "fetched_at": r.fetched_at.isoformat(), "game_ref": r.game_ref,
    } for r in chosen]
