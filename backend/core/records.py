"""
Team records (W-L, W-L-T) for the season a game belongs to, every league.

Regular season only, from completed games in our own tables:
  NFL  nfl_games, weeks 1-18 of the game's season (postseason weeks excluded)
  NBA  basketball_games with season_type 2 (regular season) in the game's
       season (Oct-Jun). Rows loaded before season_type existed (NULL) count
       too, until the next refresh fills it.
  CFB  league_games, season_type 'regular', the game's season

It's the record ENTERING nothing in particular - simply the season so far,
which is what a schedule shows. One query per league-season, memoised for a
few minutes, so a schedule of 16 games costs one query, not 32.
"""
import time
from datetime import date
from typing import Dict, Optional, Tuple

from sqlalchemy import or_

_CACHE: Dict[tuple, Tuple[float, dict]] = {}
TTL_SECONDS = 300


def _fmt(w, l, t):
    return f"{w}-{l}-{t}" if t else f"{w}-{l}"


def _tally(rows):
    """rows of (home_key, away_key, home_score, away_score) -> {key: 'W-L'}."""
    rec = {}
    for h, a, hs, as_ in rows:
        if hs is None or as_ is None:
            continue
        for k in (h, a):
            rec.setdefault(k, [0, 0, 0])
        if hs > as_:
            rec[h][0] += 1
            rec[a][1] += 1
        elif as_ > hs:
            rec[a][0] += 1
            rec[h][1] += 1
        else:
            rec[h][2] += 1
            rec[a][2] += 1
    return {k: _fmt(*v) for k, v in rec.items()}


def _memo(key, build):
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < TTL_SECONDS:
        return hit[1]
    value = build()
    _CACHE[key] = (time.monotonic(), value)
    return value


def clear():
    _CACHE.clear()


def nba_season_start(d: date) -> date:
    return date(d.year if d.month >= 8 else d.year - 1, 8, 1)


def nfl(db, season: Optional[int]) -> dict:
    """{team_abbr: 'W-L'} for an NFL season."""
    if season is None:
        return {}
    from football.models import NFLGame as G

    def build():
        rows = (db.query(G.home_team_abbr, G.away_team_abbr, G.home_score, G.away_score)
                .filter(G.season == season, G.week <= 18, G.home_score.isnot(None)).all())
        return _tally(rows)
    return _memo(("nfl", season), build)


def nba(db, game_date: Optional[date]) -> dict:
    """{team_id: 'W-L'} for the NBA season containing game_date."""
    if game_date is None:
        return {}
    from basketball.models import Game as G
    start = nba_season_start(game_date)
    end = date(start.year + 1, 7, 31)

    def build():
        rows = (db.query(G.home_team_id, G.away_team_id, G.home_team_score, G.away_team_score)
                .filter(G.game_date >= start, G.game_date <= end, G.home_team_score.isnot(None),
                        or_(G.season_type == 2, G.season_type.is_(None))).all())
        return _tally(rows)
    return _memo(("nba", start), build)


def league(db, league_id: str, season: Optional[int]) -> dict:
    """{team_id: 'W-L'} for a league_games league (CFB)."""
    if season is None:
        return {}
    from gamelines.models import LeagueGame as G

    def build():
        rows = (db.query(G.home_team_id, G.away_team_id, G.home_score, G.away_score)
                .filter(G.league == league_id, G.season == season, G.home_score.isnot(None),
                        or_(G.season_type == "regular", G.season_type.is_(None))).all())
        return _tally(rows)
    return _memo((league_id, season), build)
