"""
Social: who can see whose bets, and the numbers shown about them.

Every definition the profile, leaderboard and streak board use lives here,
so they can't drift apart.

VISIBILITY (users.visibility)
  private    only you                                   <- the default
  followers  you and people who follow you
  public     anyone signed in; eligible for the boards

WHAT COUNTS (counts_publicly)
  A settled leg (WON / LOST / PUSH / VOID) counts toward public numbers -
  INCLUDING after its owner deletes it, unless they deleted it within
  DELETE_GRACE of tracking it. Deleting is for fixing mistakes; it can't be a
  way to wipe losses off a leaderboard. Deleted bets still settle for the
  same reason (main.resolve_pending_bets).

UNIT = THE SLIP
  Numbers are per slip, using the slip result rule in core/slips.py (a
  single is a one-leg slip). The same unit history and the calendar use.

WIN RATE = won / (won + lost). Pushes and voids are left out of both sides.

DAY a slip is decided (decided_day): the earliest losing leg's game day for
  a lost slip, otherwise the latest game day among its legs; falls back to
  the settled time, then placement. Mirrors frontend utils/betCalendar.js.

STREAK: consecutive slip results, newest first, ordered by decided day then
  settle time. Pushes and voids neither extend nor break a streak.

WEEKLY LEADERBOARD: slips decided Monday-Sunday (US Eastern) this week,
  public profiles only, at least MIN_WEEKLY_SLIPS won+lost to qualify - so
  1-for-1 can't top 40-for-55. Sorted by win rate, then wins.

HOT BOARD: current winning streak of at least MIN_STREAK, public profiles.
"""
import re
from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, List, Optional

from core import clock, slips as slip_rules
from core.models import Bet, Follow, User

DELETE_GRACE = timedelta(minutes=15)
MIN_WEEKLY_SLIPS = 10
MIN_STREAK = 3
VISIBILITIES = ("private", "followers", "public")
USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")


def normalise_username(raw: str) -> Optional[str]:
    u = (raw or "").strip().lower().lstrip("@")
    return u if USERNAME_RE.match(u) else None


# --- visibility ------------------------------------------------------------------

def follows(db, follower_id: int, followee_id: int) -> bool:
    return db.query(Follow.id).filter_by(follower_id=follower_id, followee_id=followee_id).first() is not None


def can_view(db, viewer: User, owner: User) -> bool:
    if viewer is not None and viewer.id == owner.id:
        return True
    vis = owner.visibility or "private"
    if vis == "public":
        return True
    if vis == "followers" and viewer is not None:
        return follows(db, viewer.id, owner.id)
    return False


# --- what counts --------------------------------------------------------------------

def _status(b) -> str:
    return getattr(b.status, "value", b.status)


def counts_publicly(b) -> bool:
    if b.deleted_at is None:
        return True
    if b.created_at is None:
        return False
    d, c = b.deleted_at, b.created_at
    if (d.tzinfo is None) != (c.tzinfo is None):
        d, c = d.replace(tzinfo=None), c.replace(tzinfo=None)
    return d - c > DELETE_GRACE


def _game_dates(db, bets) -> Dict[tuple, date]:
    """(league, game_ref) -> game date, one query per league."""
    from basketball.models import Game
    from football.models import NFLGame
    from gamelines.models import LeagueGame
    want = defaultdict(set)
    for b in bets:
        if b.league and b.game_ref and str(b.game_ref).isdigit():
            want[b.league].add(int(b.game_ref))
    out = {}
    for league, ids in want.items():
        model = NFLGame if league == "nfl" else Game if league == "nba" else LeagueGame
        for gid, gd in db.query(model.id, model.game_date).filter(model.id.in_(ids)).all():
            out[(league, str(gid))] = gd
    return out


def _leg_day(b, dates) -> Optional[date]:
    gd = dates.get((b.league, str(b.game_ref))) if b.game_ref else None
    if gd:
        return gd
    if b.settled_at is not None:
        return clock.et_date(b.settled_at)
    return clock.et_date(b.created_at) if b.created_at else None


def decided_day(legs, result: str, dates=None) -> Optional[date]:
    dates = dates or {}
    if result == "LOST":
        lost = sorted(d for d in (_leg_day(b, dates) for b in legs if _status(b) == "LOST") if d)
        if lost:
            return lost[0]
    days = sorted(d for d in (_leg_day(b, dates) for b in legs) if d)
    return days[-1] if days else None


def settled_slips(db, user_id: int) -> List[dict]:
    """The user's slips that count publicly and have a final result, oldest first."""
    bets = db.query(Bet).filter(Bet.user_id == user_id).all()
    dates = _game_dates(db, bets)
    groups = defaultdict(list)
    for b in bets:
        if counts_publicly(b):
            groups[b.slip_id or f"single-{b.id}"].append(b)
    out = []
    for key, legs in groups.items():
        result = slip_rules.slip_result([_status(b) for b in legs])
        if result == "PENDING":
            continue
        settled = max((b.settled_at for b in legs if b.settled_at), default=None)
        out.append({"key": key, "result": result, "day": decided_day(legs, result, dates), "settled_at": settled})
    out.sort(key=lambda x: (x["day"] or date.min, str(x["settled_at"] or "")))
    return out


def summarise(slips: List[dict]) -> dict:
    won = sum(1 for s in slips if s["result"] == "WON")
    lost = sum(1 for s in slips if s["result"] == "LOST")
    push = sum(1 for s in slips if s["result"] in ("PUSH", "VOID"))
    return {"won": won, "lost": lost, "push": push,
            "win_rate": round(100 * won / (won + lost)) if won + lost else None}


def current_streak(slips: List[dict]) -> dict:
    kind, n = None, 0
    for s in reversed(slips):
        r = s["result"]
        if r not in ("WON", "LOST"):
            continue
        if kind is None:
            kind = r
        if r != kind:
            break
        n += 1
    return {"kind": {"WON": "W", "LOST": "L"}.get(kind), "length": n}


def week_bounds(today: Optional[date] = None):
    today = today or clock.sports_today()
    start = today - timedelta(days=today.weekday())        # Monday
    return start, start + timedelta(days=6)


def profile_stats(db, user_id: int, today: Optional[date] = None) -> dict:
    slips = settled_slips(db, user_id)
    start, end = week_bounds(today)
    week = [s for s in slips if s["day"] and start <= s["day"] <= end]
    return {"all_time": summarise(slips), "this_week": summarise(week), "streak": current_streak(slips)}


def boards(db, today: Optional[date] = None) -> dict:
    start, end = week_bounds(today)
    users = db.query(User).filter(User.visibility == "public", User.username.isnot(None)).all()
    weekly, hot = [], []
    for u in users:
        slips = settled_slips(db, u.id)
        week = summarise([s for s in slips if s["day"] and start <= s["day"] <= end])
        avatar = f"/avatars/{u.username}?v={u.avatar_version or 0}" if u.avatar else None
        if week["won"] + week["lost"] >= MIN_WEEKLY_SLIPS:
            weekly.append({"username": u.username, "avatar_url": avatar, **week})
        st = current_streak(slips)
        if st["kind"] == "W" and st["length"] >= MIN_STREAK:
            hot.append({"username": u.username, "avatar_url": avatar, "streak": st["length"], **summarise(slips)})
    weekly.sort(key=lambda r: (-(r["win_rate"] or 0), -r["won"], r["username"]))
    hot.sort(key=lambda r: (-r["streak"], r["username"]))
    return {"week_start": start.isoformat(), "week_end": end.isoformat(),
            "min_slips": MIN_WEEKLY_SLIPS, "min_streak": MIN_STREAK,
            "weekly": weekly[:50], "hot": hot[:50]}
