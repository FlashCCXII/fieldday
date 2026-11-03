"""
Play of the Day (item 23f): one featured projection a day, by rule, with its
full track record.

RULE (no hand-picking):
  eligible  - a game that hasn't started, today or tomorrow (Eastern)
            - a POSTED line (DFS app or book), not our stand-in
            - passed every Top Picks filter: healthy (Out/Doubtful never
              reach the list), a role books list props for, real line sizes
            - not a huge gap from the line (> MAX_GAP_SDS): large "edges"
              are more often a stale line or a data error than a find
            - not this player's Play of the Day in the last REPEAT_DAYS
  ranked    - by the CALIBRATED chance (core/top_picks.calibrated - the
              model's over-confidence corrected), then the gap
  written   - once a day, from GENERATE_HOUR Eastern, and never changed
              afterwards; the result is filled in after the game
              (settle_pending), wins and losses alike

Featured projection, not advice: no "lock" language anywhere it's shown.
"""
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import Column, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.sql import func

from database.base import Base

ET = ZoneInfo("America/New_York")
GENERATE_HOUR = 10          # 10am ET: morning lines are up, inactives mostly known
MAX_GAP_SDS = 2.5
REPEAT_DAYS = 7


class PlayOfDay(Base):
    __tablename__ = "play_of_day"
    __table_args__ = (UniqueConstraint("day", name="uq_play_of_day_day"),)

    id = Column(Integer, primary_key=True)
    day = Column(Date, nullable=False)                 # Eastern date it was featured
    league = Column(String, nullable=False)
    game_id = Column(Integer, nullable=False)
    game_date = Column(Date)
    matchup = Column(String)
    player_id = Column(String, nullable=False)
    player_name = Column(String)
    team_abbr = Column(String)
    position = Column(String)
    is_home = Column(Integer)
    opponent_team_id = Column(Integer)
    market = Column(String, nullable=False)
    line = Column(Float, nullable=False)
    line_book = Column(String)
    side = Column(String, nullable=False)              # OVER / UNDER
    chance = Column(Float, nullable=False)             # calibrated %, as shown
    projected = Column(Float)
    recent_avg = Column(Float)
    reason = Column(String)
    model_version = Column(String)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    actual = Column(Float)
    outcome = Column(String)                           # hit / miss / push / dnp; NULL = pending
    settled_at = Column(DateTime(timezone=True))


def _now_et(now: Optional[datetime] = None) -> datetime:
    return (now or datetime.now(ET)).astimezone(ET)


SHORT = {"PTS": "points", "REB": "rebounds", "AST": "assists", "3PM": "threes", "STL": "steals", "BLK": "blocks",
         "TOV": "turnovers", "PRA": "points + rebounds + assists", "PR": "points + rebounds",
         "PA": "points + assists", "RA": "rebounds + assists", "STOCKS": "steals + blocks",
         "FANTASY": "fantasy points", "FTM": "free throws", "FGM": "field goals"}


def market_label(market: str) -> str:
    m = str(market or "").upper()
    return SHORT.get(m, m.replace("_", " ").lower())


def reason_for(p: dict, label: str = "") -> str:
    """The stat strip as text (item 25c): 'Averaging 4.3 · Expected 3.8 · Line 6.5 (UNDER)'."""
    return (f"Averaging {p['recent_avg']:g} · Expected {p['projected']:g} · Line {p['line']:g} "
            f"({'OVER' if p['direction'] == 'OVER' else 'UNDER'})")


def choose(db, now: Optional[datetime] = None) -> Optional[dict]:
    """The pick the rule selects right now (not saved)."""
    from hub import home
    today = _now_et(now).date()
    recent = {pid for (pid,) in db.query(PlayOfDay.player_id).filter(PlayOfDay.day >= today - timedelta(days=REPEAT_DAYS))}
    best = None
    for p in home.top_picks(db)["picks"]:
        gd = p.get("game_date")
        gd = date.fromisoformat(gd) if isinstance(gd, str) else gd
        if gd is None or not (today <= gd <= today + timedelta(days=1)):
            continue
        if not p.get("line_book") or str(p["player_id"]) in recent:
            continue
        if abs(p.get("gap_sds") or 0) > MAX_GAP_SDS:
            continue
        key = (p.get("probability") or 0, abs(p.get("gap_sds") or 0))
        if best is None or key > best[0]:
            best = (key, p)
    return best[1] if best else None


def today(db, now: Optional[datetime] = None) -> Optional[PlayOfDay]:
    return db.query(PlayOfDay).filter(PlayOfDay.day == _now_et(now).date()).one_or_none()


def ensure_today(db, now: Optional[datetime] = None, force: bool = False) -> Optional[PlayOfDay]:
    """Today's play - written the first time this runs after GENERATE_HOUR ET, then frozen."""
    from core.model_version import model_version
    t = _now_et(now)
    existing = db.query(PlayOfDay).filter(PlayOfDay.day == t.date()).one_or_none()
    if existing is not None or (t.hour < GENERATE_HOUR and not force):
        return existing
    p = choose(db, now)
    if p is None:
        return None
    gd = p.get("game_date")
    row = PlayOfDay(
        day=t.date(), league=p["league"], game_id=int(p["game_id"]),
        game_date=date.fromisoformat(gd) if isinstance(gd, str) else gd, matchup=p.get("matchup"),
        player_id=str(p["player_id"]), player_name=p.get("player_name"), team_abbr=p.get("team_abbr"),
        position=p.get("position"), is_home=int(bool(p.get("is_home"))), opponent_team_id=p.get("opponent_team_id"),
        market=p["prop"], line=float(p["line"]), line_book=p.get("line_book"), side=p["direction"],
        chance=float(p["probability"]), projected=p.get("projected"), recent_avg=p.get("recent_avg"),
        reason=reason_for(p, market_label(p["prop"])), model_version=model_version(p["league"]),
    )
    db.add(row)
    db.commit()
    return row


def settle_pending(db, log=print) -> int:
    """Fill in results for finished games - every play, hit or miss."""
    from datetime import timezone
    from history.archive import _final_and_lines
    n = 0
    for row in db.query(PlayOfDay).filter(PlayOfDay.outcome.is_(None)):
        try:
            final, lines = _final_and_lines(db, row.league, row.game_id)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            log(f"  play of the day {row.day}: {type(exc).__name__}: {exc}")
            continue
        if not final:
            continue
        played, value = lines.get(str(row.player_id), (False, None))
        if not played:
            row.outcome = "dnp"
        else:
            v = value(row.market)
            if v is None:
                continue
            row.actual = float(v)
            row.outcome = ("push" if v == row.line else
                           "hit" if (v > row.line) == (row.side == "OVER") else "miss")
        row.settled_at = datetime.now(timezone.utc)
        n += 1
    db.commit()
    return n


def out(row: PlayOfDay) -> dict:
    return {"day": row.day.isoformat(), "league": row.league, "game_id": row.game_id,
            "game_date": row.game_date.isoformat() if row.game_date else None, "matchup": row.matchup,
            "player_id": row.player_id, "player_name": row.player_name, "team_abbr": row.team_abbr,
            "position": row.position, "is_home": bool(row.is_home), "opponent_team_id": row.opponent_team_id,
            "market": row.market, "line": row.line, "line_book": row.line_book, "side": row.side,
            "chance": round(row.chance), "projected": row.projected, "recent_avg": row.recent_avg, "reason": row.reason,
            "actual": row.actual, "outcome": row.outcome}


def record(db) -> dict:
    rows = db.query(PlayOfDay.outcome).filter(PlayOfDay.outcome.in_(("hit", "miss"))).all()
    return {"hits": sum(1 for (o,) in rows if o == "hit"), "n": len(rows)}


def history(db, limit: int = 60) -> list:
    return [out(r) for r in db.query(PlayOfDay).order_by(PlayOfDay.day.desc()).limit(limit)]
