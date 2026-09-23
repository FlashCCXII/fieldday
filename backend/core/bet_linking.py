"""
Attach a bet to the game it was about, when the client didn't say.

WHY

A bet settles itself only when it's linked to a game: the resolver finds the
game, waits for it to be final, then reads the box score. Bets tracked from the
matchup screen carry the game id. Bets tracked from the standalone Projections
page never did. The screen even said so ("No game linked, so you'll need to
set the result yourself"), and those bets sat pending until someone set them
by hand.

That's unnecessary. Every bet already stores the player or team, the opponent,
and when it was placed. That identifies the game: it's the next meeting between
those two sides. This module works that out.

TWO RULES, BECAUSE THEY KNOW DIFFERENT THINGS

  at placement     The game hasn't been played, so the answer is exact: the
                   next UNPLAYED fixture between the two sides. This is the
                   normal path from now on.

  after the fact   For bets already placed with no link. Now the game may be
                   final, so "unplayed" can't be the test. The rule is the first
                   meeting on or after the day the bet was placed, starting one
                   day EARLIER: created_at is UTC, US games are dated locally,
                   and a Thursday-night bet placed at 01:00 UTC Friday belongs
                   to Thursday's game. Where that allowance matters the match
                   is marked "inferred_late", so the history screen can say how
                   it was matched and the user can correct it.

Both look at most LOOKAHEAD_DAYS ahead. Past that, "the next meeting" is more
likely a different bet than a delayed one, and a wrong link would settle a bet
against the wrong game, which is worse than leaving it pending.

A bet whose side can't be established (a player with no team on record) stays
unlinked and manual. Guessing is exactly what this avoids.
"""

from datetime import timedelta
from typing import Optional, Tuple

from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from basketball.models import Game, PlayerGameStats
from core import leagues
from core.models import Bet
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam

LOOKAHEAD_DAYS = 14

SOURCE_CLIENT = "client"          # the screen that created the bet knew the game
SOURCE_PLACEMENT = "inferred"     # matched at placement: next unplayed fixture
SOURCE_LATE = "inferred_late"     # matched afterwards from the placement date


def _has_game(bet: Bet) -> bool:
    return (bet.game_ref is not None or bet.nfl_game_id is not None
            or bet.basketball_game_id is not None)


# --- NFL --------------------------------------------------------------------

def _nfl_subject_abbr(db: Session, bet: Bet) -> Optional[str]:
    if bet.nfl_team_id is not None:
        return db.query(NFLTeam.team_abbr).filter(NFLTeam.id == bet.nfl_team_id).scalar()
    if bet.nfl_player_id is not None:
        return db.query(NFLPlayer.team_abbr).filter(NFLPlayer.id == bet.nfl_player_id).scalar()
    return None


def _nfl_player_team_in(db: Session, player_id, game_id) -> Optional[str]:
    """The team a player actually played FOR in a given game, if he played."""
    return (db.query(NFLPlayerGameStats.team_abbr)
            .filter(NFLPlayerGameStats.player_id == player_id,
                    NFLPlayerGameStats.game_id == game_id)
            .scalar())


def _nfl_candidates(db, opp_abbr, start, end, unplayed_only):
    q = db.query(NFLGame).filter(
        or_(NFLGame.home_team_abbr == opp_abbr, NFLGame.away_team_abbr == opp_abbr),
        NFLGame.game_date >= start, NFLGame.game_date <= end,
    )
    if unplayed_only:
        q = q.filter(NFLGame.home_score.is_(None))
    return q.order_by(NFLGame.game_date).all()


def _nfl_match(db: Session, bet: Bet, start, end, unplayed_only) -> Optional[int]:
    opp_abbr = db.query(NFLTeam.team_abbr).filter(NFLTeam.id == bet.opponent_team_id).scalar()
    if not opp_abbr:
        return None
    current = _nfl_subject_abbr(db, bet)
    for game in _nfl_candidates(db, opp_abbr, start, end, unplayed_only):
        other = game.away_team_abbr if game.home_team_abbr == opp_abbr else game.home_team_abbr
        if bet.nfl_player_id is not None:
            # A game already played says which side he was on. Trust that over
            # his CURRENT roster entry, which is wrong for anyone traded since.
            played_for = _nfl_player_team_in(db, bet.nfl_player_id, game.id)
            side = played_for or current
        else:
            side = current
        if side and side == other:
            return game.id
    return None


# --- NBA --------------------------------------------------------------------

def _nba_player_team(db: Session, player_id) -> Optional[int]:
    """basketball_players has no team column; the latest box score is the record."""
    return (db.query(PlayerGameStats.team_id)
            .join(Game, PlayerGameStats.game_id == Game.id)
            .filter(PlayerGameStats.player_id == player_id)
            .order_by(desc(Game.game_date))
            .limit(1).scalar())


def _nba_match(db: Session, bet: Bet, start, end, unplayed_only) -> Optional[int]:
    opp = bet.opponent_team_id
    if opp is None:
        return None
    q = db.query(Game).filter(
        or_(Game.home_team_id == opp, Game.away_team_id == opp),
        Game.game_date >= start, Game.game_date <= end,
    )
    if unplayed_only:
        q = q.filter(Game.home_team_score.is_(None))
    current = (bet.basketball_team_id if bet.basketball_team_id is not None
               else _nba_player_team(db, bet.basketball_player_id))
    for game in q.order_by(Game.game_date).all():
        other = game.away_team_id if game.home_team_id == opp else game.home_team_id
        side = current
        if bet.basketball_player_id is not None:
            played_for = (db.query(PlayerGameStats.team_id)
                          .filter(PlayerGameStats.player_id == bet.basketball_player_id,
                                  PlayerGameStats.game_id == game.id).scalar())
            side = played_for or current
        if side is not None and side == other:
            return game.id
    return None


# --- Public -----------------------------------------------------------------

# Per-league matchers and game setters, keyed by league id (core/leagues.py).
# A new league registers its own here instead of adding a branch. A league
# with no matcher simply can't be auto-linked, which leaves its bets
# manual-only rather than failing.
MATCHERS = {
    "nfl": _nfl_match,
    "nba": _nba_match,
}


def _set_legacy_nfl(bet: Bet, game_id) -> None:
    bet.nfl_game_id = game_id


def _set_legacy_nba(bet: Bet, game_id) -> None:
    bet.basketball_game_id = game_id


# Leagues that still carry per-league game columns. New leagues have none and
# store only the generic game_ref.
LEGACY_GAME_SETTERS = {
    "nfl": _set_legacy_nfl,
    "nba": _set_legacy_nba,
}


def _match(db: Session, bet: Bet, start, end, unplayed_only) -> Optional[int]:
    matcher = MATCHERS.get(leagues.league_id_for_bet(bet))
    return matcher(db, bet, start, end, unplayed_only) if matcher else None


def _set_game(bet: Bet, game_id: int, source: str) -> None:
    league_id = leagues.league_id_for_bet(bet)
    setter = LEGACY_GAME_SETTERS.get(league_id)
    if setter:
        setter(bet, game_id)
    bet.game_ref = str(game_id)
    bet.game_link_source = source


def _window_start(moment):
    """
    First game date a bet placed at `moment` (UTC) can be about.

    Before 12:00 UTC it's still the previous evening across the US, where
    games are dated locally, so the previous day counts. After that it doesn't.
    """
    day = moment.date()
    return day - timedelta(days=1) if moment.hour < 12 else day


def link_at_placement(db: Session, bet: Bet, now) -> Tuple[bool, Optional[str]]:
    """
    Link a NEW bet to the next unplayed meeting of its two sides.

    `now` is the placement time in UTC. Returns (linked, source). A bet that
    already names its game keeps it and is marked as client-linked.
    """
    if _has_game(bet):
        bet.game_link_source = SOURCE_CLIENT
        return True, SOURCE_CLIENT
    start = _window_start(now)
    game_id = _match(db, bet, start, start + timedelta(days=LOOKAHEAD_DAYS),
                     unplayed_only=True)
    if game_id is None:
        return False, None
    _set_game(bet, game_id, SOURCE_PLACEMENT)
    return True, SOURCE_PLACEMENT


def link_after_the_fact(db: Session, bet: Bet) -> bool:
    """
    Link an EXISTING unlinked bet using the date it was placed.

    For bets tracked before placement-time linking existed. Idempotent: an
    already-linked bet is left exactly as it is.
    """
    if _has_game(bet) or bet.created_at is None:
        return False
    # The previous day counts only for bets placed before 12:00 UTC (still the
    # previous evening in the US). Later than that, a bet can't be about last
    # night's game, and allowing it would risk matching the wrong half of a
    # back-to-back - NBA teams do meet on consecutive nights.
    start = _window_start(bet.created_at)
    game_id = _match(db, bet, start, start + timedelta(days=LOOKAHEAD_DAYS),
                     unplayed_only=False)
    if game_id is None:
        return False
    _set_game(bet, game_id, SOURCE_LATE)
    return True
