"""
Settlement and linking for bets on league-generic leagues.

A bet here is (league, game_ref = league_games.id, subject_kind = "team",
subject_ref = league_teams.id), plus opponent_team_id (league_teams.id).
Registered with core/bet_resolution.SETTLERS and core/bet_linking.MATCHERS
for every league whose storage is "gamelines" - see register().
"""
from datetime import timedelta
from typing import Optional

from sqlalchemy import or_

from gamelines.models import LeagueGame

LOOKAHEAD_DAYS = 14


def _find_game(db, bet) -> Optional[LeagueGame]:
    if not bet.game_ref:
        return None
    try:
        gid = int(bet.game_ref)
    except ValueError:
        return None
    return db.query(LeagueGame).filter(LeagueGame.league == bet.league, LeagueGame.id == gid).first()


def _is_final(game: LeagueGame) -> bool:
    return game.home_score is not None and game.away_score is not None


def _actual(db, bet, game: LeagueGame, prop: str):
    from core.bet_resolution import Verdict, _moneyline_verdict, _pending, _spread_verdict
    if bet.subject_kind != "team":
        return _pending("Only team markets exist for this league.")
    team = int(bet.subject_ref)
    args = (bet, team, game.home_team_id, game.away_team_id, game.home_score, game.away_score)
    if prop == "MONEYLINE":
        return _moneyline_verdict(*args)
    if prop == "SPREAD":
        return _spread_verdict(*args)
    if team not in (game.home_team_id, game.away_team_id):
        return _pending("Bet's team is not one of the two sides in this game.")
    if prop == "COMBINED_SCORE":
        return Verdict(None, float(game.home_score + game.away_score), "")
    if prop == "TEAM_POINTS":
        mine = game.home_score if team == game.home_team_id else game.away_score
        return Verdict(None, float(mine), "")
    return _pending(f"'{prop}' can't be settled automatically - confirm it manually.")


def _match(db, bet, start, end, unplayed_only) -> Optional[int]:
    """The bet's team against its opponent, inside the window."""
    if bet.subject_kind != "team" or not bet.subject_ref or bet.opponent_team_id is None:
        return None
    team, opp = int(bet.subject_ref), int(bet.opponent_team_id)
    # The window may arrive as datetimes or dates; compare on dates.
    first = start.date() if hasattr(start, "hour") else start
    last = end.date() if hasattr(end, "hour") else end
    q = db.query(LeagueGame).filter(
        LeagueGame.league == bet.league,
        or_((LeagueGame.home_team_id == team) & (LeagueGame.away_team_id == opp),
            (LeagueGame.home_team_id == opp) & (LeagueGame.away_team_id == team)),
        LeagueGame.game_date >= first,
        LeagueGame.game_date <= last,
    )
    if unplayed_only:
        q = q.filter(LeagueGame.home_score.is_(None))
    g = q.order_by(LeagueGame.game_date).first()
    return g.id if g else None


def register():
    """Wire every gamelines league into settlement and linking."""
    from core import bet_linking, bet_resolution, leagues
    for lg in leagues.LEAGUES.values():
        if lg.storage == "gamelines":
            bet_resolution.SETTLERS.setdefault(lg.id, (_find_game, _is_final, _actual))
            bet_linking.MATCHERS.setdefault(lg.id, _match)
