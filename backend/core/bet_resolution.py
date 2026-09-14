# backend/core/bet_resolution.py
#
# Turns a PENDING bet into WON / LOST / PUSH by looking up what actually
# happened in the game it was placed on.
#
# Design notes
# ------------
# * Everything here branches on `bet.sport` FIRST. NBA and NFL team ids overlap
#   (ESPN NBA ids run 1-30, nflverse team ids 1-32), so any lookup that doesn't
#   know the sport will happily return the wrong league's row.
# * Resolution is pure and read-only - it returns a verdict and lets the caller
#   decide whether to persist it. That keeps it testable without a session that
#   can commit.
# * A bet is only resolvable if the game has finished. "Finished" means the
#   score columns are populated: both seeders insert future games with null
#   scores, so a null score is exactly "hasn't been played yet".
# * Not every market can be settled automatically, and the honest answer for
#   those is to say so rather than guess. See UNRESOLVABLE_PROPS.

from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from basketball.models import Game, PlayerGameStats, TeamGameStats
from basketball.projection_engine import VALID_STATS as NBA_PLAYER_STATS
from football.models import NFLGame, NFLPlayerGameStats, NFLTeam, NFLTeamGameStats
from football.projection_engine import NFL_VALID_PLAYER_STATS
from football.team_projection_engine import NFL_VALID_TEAM_STATS

from .models import Bet, BetDirection, BetStatus, Sport

# NBA team markets that map to a single TeamGameStats column.
NBA_TEAM_STATS = {
    "TEAM_POINTS": "points",
    "TEAM_REB": "rebounds",
    "TEAM_AST": "assists",
}

# Markets whose stored (line, direction) pair doesn't have an unambiguous
# meaning, so they are never auto-settled.
#
# SPREAD is the live example: the projection endpoint returns a spread in
# betting convention (negative = favoured), but the *user* types the line
# freehand, and "OVER -3.5" has no agreed reading - it could mean "covers" or
# "the margin exceeds -3.5", which are different bets when the sign flips.
# Rather than pick one and silently settle half the user's bets wrongly, these
# are surfaced in the UI for manual confirmation.
UNRESOLVABLE_PROPS = {"SPREAD"}


@dataclass(frozen=True)
class Verdict:
    """Outcome of trying to settle one bet."""
    status: Optional[BetStatus]      # None when it can't be settled yet
    actual: Optional[float]
    reason: str                      # human-readable, surfaced in the API

    @property
    def settled(self) -> bool:
        return self.status is not None


def _pending(reason: str) -> Verdict:
    return Verdict(status=None, actual=None, reason=reason)


# --- Game lookup ------------------------------------------------------------

def _nba_game(db: Session, bet: Bet) -> Optional[Game]:
    if not bet.basketball_game_id:
        return None
    return db.query(Game).filter(Game.id == bet.basketball_game_id).first()


def _nfl_game(db: Session, bet: Bet) -> Optional[NFLGame]:
    if not bet.nfl_game_id:
        return None
    return db.query(NFLGame).filter(NFLGame.id == bet.nfl_game_id).first()


def _nba_final(game: Game) -> bool:
    return game.home_team_score is not None and game.away_team_score is not None


def _nfl_final(game: NFLGame) -> bool:
    return game.home_score is not None and game.away_score is not None


# --- Actual-value extraction ------------------------------------------------

def _nba_actual(db: Session, bet: Bet, game: Game, prop: str) -> Verdict:
    if bet.basketball_player_id:
        stat_col = NBA_PLAYER_STATS.get(prop.lower())
        if not stat_col:
            return _pending(f"No NBA player stat mapped to '{bet.prop_type}'.")
        row = (
            db.query(PlayerGameStats)
            .filter(
                PlayerGameStats.player_id == bet.basketball_player_id,
                PlayerGameStats.game_id == game.id,
            )
            .first()
        )
        if row is None:
            # The game is final but this player has no box-score line: they did
            # not play. That is not a loss - most books void a DNP prop.
            return Verdict(BetStatus.VOID, None, "Player did not appear in this game.")
        return Verdict(None, float(getattr(row, stat_col) or 0), "")

    if prop == "COMBINED_SCORE":
        return Verdict(None, float(game.home_team_score + game.away_team_score), "")

    if prop == "MONEYLINE":
        return _moneyline_verdict(
            bet,
            team_id=bet.basketball_team_id,
            home_id=game.home_team_id,
            away_id=game.away_team_id,
            home_score=game.home_team_score,
            away_score=game.away_team_score,
        )

    stat_col = NBA_TEAM_STATS.get(prop)
    if not stat_col:
        return _pending(f"No NBA team stat mapped to '{bet.prop_type}'.")
    row = (
        db.query(TeamGameStats)
        .filter(
            TeamGameStats.team_id == bet.basketball_team_id,
            TeamGameStats.game_id == game.id,
        )
        .first()
    )
    if row is None:
        return _pending("No team box score recorded for this game yet.")
    return Verdict(None, float(getattr(row, stat_col) or 0), "")


def _nfl_actual(db: Session, bet: Bet, game: NFLGame, prop: str) -> Verdict:
    if bet.nfl_player_id:
        stat_col = NFL_VALID_PLAYER_STATS.get(prop)
        if not stat_col:
            return _pending(f"No NFL player stat mapped to '{bet.prop_type}'.")
        row = (
            db.query(NFLPlayerGameStats)
            .filter(
                NFLPlayerGameStats.player_id == bet.nfl_player_id,
                NFLPlayerGameStats.game_id == game.id,
            )
            .first()
        )
        if row is None:
            return Verdict(BetStatus.VOID, None, "Player did not appear in this game.")
        # A player can be active with a zero line (the snap-count filter keeps
        # those rows deliberately), so 0 here is a real result, not missing data.
        return Verdict(None, float(getattr(row, stat_col) or 0), "")

    # Team markets need the team's abbreviation, since NFLGame stores sides as
    # abbreviations rather than ids.
    team = db.query(NFLTeam).filter(NFLTeam.id == bet.nfl_team_id).first()
    if team is None:
        return _pending("Bet has no NFL team attached.")

    if prop == "COMBINED_SCORE":
        return Verdict(None, float(game.home_score + game.away_score), "")

    if prop == "MONEYLINE":
        return _moneyline_verdict(
            bet,
            team_id=team.team_abbr,
            home_id=game.home_team_abbr,
            away_id=game.away_team_abbr,
            home_score=game.home_score,
            away_score=game.away_score,
        )

    stat_col = NFL_VALID_TEAM_STATS.get(prop)
    if not stat_col:
        return _pending(f"No NFL team stat mapped to '{bet.prop_type}'.")
    row = (
        db.query(NFLTeamGameStats)
        .filter(
            NFLTeamGameStats.team_id == bet.nfl_team_id,
            NFLTeamGameStats.game_id == game.id,
        )
        .first()
    )
    if row is None:
        return _pending("No team box score recorded for this game yet.")
    return Verdict(None, float(getattr(row, stat_col) or 0), "")


def _moneyline_verdict(bet, team_id, home_id, away_id, home_score, away_score) -> Verdict:
    """
    Moneyline has no line to compare against - it's just "did my team win".
    Direction is ignored: OVER/UNDER is meaningless on a win market, and the UI
    doesn't ask for it.
    """
    if team_id == home_id:
        mine, theirs = home_score, away_score
    elif team_id == away_id:
        mine, theirs = away_score, home_score
    else:
        return _pending("Bet's team is not one of the two sides in this game.")

    if mine == theirs:
        return Verdict(BetStatus.PUSH, float(mine), "Game ended level.")
    status = BetStatus.WON if mine > theirs else BetStatus.LOST
    return Verdict(status, float(mine), "Moneyline settled on final score.")


# --- Public API -------------------------------------------------------------

def resolve_bet(db: Session, bet: Bet) -> Verdict:
    """
    Decide what a pending bet should become. Read-only; caller persists.
    """
    if bet.status != BetStatus.PENDING:
        return _pending("Already settled.")

    prop = (bet.prop_type or "").upper()
    if prop in UNRESOLVABLE_PROPS:
        return _pending(
            f"'{bet.prop_type}' can't be settled automatically - "
            "confirm the result manually."
        )

    if bet.sport == Sport.BASKETBALL:
        game = _nba_game(db, bet)
        if game is None:
            return _pending("No game linked to this bet.")
        if not _nba_final(game):
            return _pending("Game hasn't finished yet.")
        outcome = _nba_actual(db, bet, game, prop)
    elif bet.sport == Sport.FOOTBALL:
        game = _nfl_game(db, bet)
        if game is None:
            return _pending("No game linked to this bet.")
        if not _nfl_final(game):
            return _pending("Game hasn't finished yet.")
        outcome = _nfl_actual(db, bet, game, prop)
    else:
        return _pending(f"Unsupported sport {bet.sport!r}.")

    # Markets that settle themselves (moneyline, DNP voids) come back with a
    # status already decided.
    if outcome.status is not None or outcome.actual is None:
        return outcome

    return _compare_to_line(bet, outcome.actual)


def _compare_to_line(bet: Bet, actual: float) -> Verdict:
    line = float(bet.line)
    if actual == line:
        # Exact landings are possible whenever the user types a whole-number
        # line, which is why PUSH exists as a status at all.
        return Verdict(BetStatus.PUSH, actual, f"Landed exactly on {line:g}.")

    cleared = actual > line
    won = cleared if bet.direction == BetDirection.OVER else not cleared
    side = "Over" if bet.direction == BetDirection.OVER else "Under"
    return Verdict(
        BetStatus.WON if won else BetStatus.LOST,
        actual,
        f"{side} {line:g} - actual {actual:g}.",
    )


def apply_verdict(bet: Bet, verdict: Verdict, settled_by: str = "auto") -> bool:
    """
    Write a verdict onto a bet. Returns whether anything changed, so the caller
    can report a count and skip the commit when nothing moved.
    """
    if not verdict.settled:
        return False
    bet.status = verdict.status
    bet.actual_value = verdict.actual
    bet.settled_by = settled_by
    from sqlalchemy.sql import func  # local import: only needed on the write path
    bet.settled_at = func.now()
    return True
