"""
What "today" and "kickoff" mean, for every league.

The server runs in UTC. US sports are scheduled and dated in US Eastern, and
UTC midnight is 8pm Eastern (7pm in winter) - right in the middle of the
evening slate. With `date.today()` the whole of Sunday's schedule, Sunday
Night Football included, disappeared from the site at 8pm ET, before SNF had
kicked off (reported 27 Sept 2026). Same for NBA evenings and CFB Saturdays.

So:
  sports_today()   the calendar date in US Eastern - the date games are listed under
  start_utc()      an Eastern date + "HH:MM" kickoff -> an aware UTC datetime
  et_date()        an aware datetime -> its Eastern calendar date
  iso_utc()        an aware datetime -> "2026-09-27T00:20:00Z" for the client,
                   which shows it in the VIEWER's own timezone
"""
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

# A game stays listed after its date until it has a final score, but not for
# ever: a score that never arrives (a postponement, a feed gap) mustn't pin a
# game to the schedule. One day covers late West Coast finishes and the gap
# before the next data refresh posts the result.
UNFINISHED_GRACE_DAYS = 1


def now_et(now: Optional[datetime] = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:                      # naive -> treat as UTC
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(ET)


def sports_today(now: Optional[datetime] = None) -> date:
    return now_et(now).date()


def start_utc(game_date: Optional[date], hhmm: Optional[str]) -> Optional[datetime]:
    """An Eastern date and wall-clock kickoff ("20:20") -> aware UTC datetime."""
    if game_date is None or not hhmm:
        return None
    try:
        h, m = (int(x) for x in str(hhmm).split(":")[:2])
    except ValueError:
        return None
    return datetime.combine(game_date, time(h, m), tzinfo=ET).astimezone(timezone.utc)


def et_date(moment: Optional[datetime]) -> Optional[date]:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ET).date()


def iso_utc(moment: Optional[datetime]) -> Optional[str]:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def listing_floor(today: date) -> date:
    """Earliest game date the schedule still shows (for unfinished games)."""
    return today - timedelta(days=UNFINISHED_GRACE_DAYS)


def has_started(start_at: Optional[str], now: Optional[datetime] = None) -> bool:
    """True once an ISO-UTC kickoff (iso_utc's format) has passed. Unknown -> False."""
    if not start_at:
        return False
    try:
        kick = datetime.fromisoformat(str(start_at).replace("Z", "+00:00"))
    except ValueError:
        return False
    return (now or datetime.now(timezone.utc)) >= kick
