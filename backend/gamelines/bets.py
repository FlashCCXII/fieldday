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
    from core.bet_resolution import BetStatus, Verdict, _moneyline_verdict, _pending, _spread_verdict
    from gamelines import sports
    if bet.subject_kind == "player":
        return _player_actual(db, bet, game, prop)
    if bet.subject_kind != "team":
        return _pending("Bet must be on a team or a player.")
    team = int(bet.subject_ref)
    draw_sport = sports.config(game.league)["ties"] == "draw"
    # Soccer markets settle on 90 minutes; everything else on the final score
    # (NHL's includes OT and the shootout winner's goal, as books settle).
    hs, as_ = game.home_score, game.away_score
    if draw_sport and game.home_score_reg is not None and game.away_score_reg is not None:
        hs, as_ = game.home_score_reg, game.away_score_reg
    args = (bet, team, game.home_team_id, game.away_team_id, hs, as_)
    if prop == "MONEYLINE":
        if draw_sport and hs == as_:
            return Verdict(BetStatus.LOST, float(hs), "Draw - a 'wins in 90' bet loses.")
        return _moneyline_verdict(*args)
    if prop == "SPREAD":
        return _spread_verdict(*args)
    if team not in (game.home_team_id, game.away_team_id):
        return _pending("Bet's team is not one of the two sides in this game.")
    if prop == "COMBINED_SCORE":
        return Verdict(None, float(hs + as_), "")
    if prop == "TEAM_POINTS":
        return Verdict(None, float(hs if team == game.home_team_id else as_), "")
    # Yes/no markets: 1 = yes, settled against a 0.5 line (OVER = yes).
    if prop == "DRAW":
        return Verdict(None, 1.0 if hs == as_ else 0.0, "")
    if prop == "BTTS":
        return Verdict(None, 1.0 if hs > 0 and as_ > 0 else 0.0, "")
    return _pending(f"'{prop}' can't be settled automatically - confirm it manually.")


def _player_actual(db, bet, game: LeagueGame, prop: str):
    from core.bet_resolution import BetStatus, Verdict, _pending
    from gamelines import props
    from gamelines.models import LeaguePlayerGameStat
    spec = props.market(game.league, prop)
    if spec is None:
        return _pending(f"No {game.league.upper()} player market '{prop}'.")
    row = (db.query(LeaguePlayerGameStat)
           .filter(LeaguePlayerGameStat.league == game.league, LeaguePlayerGameStat.game_id == game.id,
                   LeaguePlayerGameStat.player_id == int(bet.subject_ref)).first())
    if row is None:
        return Verdict(BetStatus.VOID, None, "Player did not appear in this game.")
    value = props.value(spec, row.stats or {})
    if value is None:
        return Verdict(BetStatus.VOID, None, "No line recorded for that market.")
    return Verdict(None, float(value), "")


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
