"""
One soccer player across every competition (Dec 2026).

Bukayo Saka in the EPL and in the Champions League is ONE player: one
league_players row (league "soccer", keyed by ESPN's athlete id), and his
projections, history and page read every competition's matches. Each match
row (league_player_game_stats) keeps its own competition, so settlement and
Past Weeks still know which game it was.

A club is matched across competitions by football-data.org's team id
(league_teams.ext_id), the same in every competition that source covers.
Other sports pass straight through: one league, one team id.
"""
from typing import Tuple

from core.request_cache import session_memo

SOCCER_LEAGUES = ("epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")
SHARED = "soccer"


def is_soccer(league: str) -> bool:
    return league in SOCCER_LEAGUES


def player_league(league: str) -> str:
    """The league_players.league a competition's players live under."""
    return SHARED if league in SOCCER_LEAGUES else league


def stat_leagues(league: str) -> Tuple[str, ...]:
    """Every competition whose matches count for this league's players."""
    return SOCCER_LEAGUES if league in SOCCER_LEAGUES else (league,)


@session_memo
def club_team_ids(db, league: str, team_id: int) -> Tuple[int, ...]:
    """This club's league_teams ids in every soccer competition (just team_id elsewhere)."""
    if league not in SOCCER_LEAGUES or team_id is None:
        return (team_id,)
    from gamelines.models import LeagueTeam
    ext = db.query(LeagueTeam.ext_id).filter(LeagueTeam.id == team_id).scalar()
    if ext is None:
        return (team_id,)
    ids = [i for (i,) in db.query(LeagueTeam.id).filter(LeagueTeam.league.in_(SOCCER_LEAGUES),
                                                        LeagueTeam.ext_id == ext)]
    return tuple(sorted(set(ids) | {team_id}))


def same_club(db, league: str, a: int, b: int) -> bool:
    return a == b or (a is not None and b is not None and b in club_team_ids(db, league, a))
