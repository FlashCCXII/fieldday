"""
Which leagues have games waiting on a result (Dec 2026).

The daily Data refresh (09:00 UTC on GitHub's scheduler, which ran 9+ hours
late on 2 Dec) was the only time box scores landed, so a pick on a 7pm ET
game stayed pending until the next morning or later: all eight NBA games of
1 Dec were unscored 13 hours after they ended. cron-job.org now triggers
results-only runs through the evening and night (weekly-refresh.yml, target
"results"), and this says which leagues each one needs, so a quiet night
costs one query and no source API calls (CFBD's free tier is 1,000 a month).

A game is waiting when it started long enough ago to be over, still has no
score, and is from the last LOOKBACK_DAYS (a postponed game stops asking
after that).
"""
from datetime import datetime, time, timedelta, timezone
from typing import Dict, Optional, Set

from core import clock
from gamelines.soccer_identity import SOCCER_LEAGUES

LOOKBACK_DAYS = 3
# Start to final, roughly, plus a margin for the source to publish the box score.
GAME_HOURS = {"nfl": 3.5, "cfb": 4.0, "nba": 2.75, "wnba": 2.5, "nhl": 3.0, "mlb": 3.5, "soccer": 2.25}


def job_league(league: str) -> str:
    """The registry league whose results job loads this one (every soccer competition rides EPL's)."""
    return "epl" if league in SOCCER_LEAGUES else league


def _utc(moment: Optional[datetime]) -> Optional[datetime]:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _nfl_kickoff(game_date, kickoff: Optional[str]) -> Optional[datetime]:
    """nflverse's kickoff is an Eastern wall-clock "20:15"."""
    try:
        hh, mm = (int(x) for x in str(kickoff).split(":")[:2])
    except (TypeError, ValueError):
        return None
    return datetime.combine(game_date, time(hh, mm), tzinfo=clock.ET).astimezone(timezone.utc)


def over(league: str, start: Optional[datetime], game_date, today, now: datetime) -> bool:
    """Whether a game that started at `start` (UTC) should have a result by `now`."""
    start = _utc(start)
    if start is None:
        return game_date < today            # no start time: only once its day has passed
    hours = GAME_HOURS["soccer" if league in SOCCER_LEAGUES else league]
    return start + timedelta(hours=hours) <= now


def waiting(db, now: Optional[datetime] = None) -> Dict[str, dict]:
    """
    {league: {"games": n, "since": when the first of them should have finished (UTC)}} for games
    that should have a result and don't. The Data refresh's results runs use it (due()), and so does
    GET /status, so a page can say a league's results are late instead of looking current.
    """
    from basketball.models import Game
    from football.models import NFLGame
    from gamelines.models import LeagueGame

    now = now or datetime.now(timezone.utc)
    today = clock.sports_today(now)
    since = today - timedelta(days=LOOKBACK_DAYS)
    out: Dict[str, dict] = {}

    def add(league, start, gdate):
        if not over(league, start, gdate, today, now):
            return
        start = _utc(start)
        hours = GAME_HOURS["soccer" if league in SOCCER_LEAGUES else league]
        done = start + timedelta(hours=hours) if start else datetime.combine(gdate, time(23, 59), tzinfo=clock.ET)
        row = out.setdefault(league, {"games": 0, "since": done})
        row["games"] += 1
        row["since"] = min(row["since"], done)

    for league, start, gdate in (db.query(LeagueGame.league, LeagueGame.start_time, LeagueGame.game_date)
                                 .filter(LeagueGame.home_score.is_(None), LeagueGame.game_date >= since,
                                         LeagueGame.game_date <= today)):
        add(league, start, gdate)
    for start, gdate in (db.query(Game.start_time, Game.game_date)
                         .filter(Game.home_team_score.is_(None), Game.game_date >= since, Game.game_date <= today)):
        add("nba", start, gdate)
    for kickoff, gdate in (db.query(NFLGame.kickoff_time, NFLGame.game_date)
                           .filter(NFLGame.home_score.is_(None), NFLGame.game_date >= since,
                                   NFLGame.game_date <= today)):
        add("nfl", _nfl_kickoff(gdate, kickoff), gdate)
    return out


def due(db, now: Optional[datetime] = None) -> Set[str]:
    """Registry league ids whose results job has something to load right now."""
    return {job_league(lg) for lg in waiting(db, now)}
