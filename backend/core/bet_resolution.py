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
from football.projection_engine import (
    NFL_ANYTIME_TD,
    NFL_COMPOSITE_STATS,
    NFL_RATE_STATS,
    NFL_VALID_PLAYER_STATS,
)
from football.team_projection_engine import NFL_VALID_TEAM_STATS

from . import leagues
from .models import Bet, BetDirection, BetStatus

# NBA team markets that map to a single TeamGameStats column.
NBA_TEAM_STATS = {
    "TEAM_POINTS": "points",
    "TEAM_REB": "rebounds",
    "TEAM_AST": "assists",
}

# Markets whose stored (line, direction) pair has no unambiguous meaning.
#
# Empty now, and kept rather than deleted because the category is real: the
# moment a market is added whose line can't be read one way, it belongs here
# instead of being guessed at.
#
# SPREAD used to be the entry. The ambiguity wasn't inherent to spreads - it
# came from the two engines quoting them with opposite signs, so "OVER -3.5"
# meant different bets in different sports. Both now report MARGIN (positive =
# won by that much), which makes a spread an ordinary number. Bets placed
# before that change carry line_basis = NULL and are still refused, by
# `_line_basis_ok` rather than by this set - the market is fine, those
# particular rows are not.
UNRESOLVABLE_PROPS: set[str] = set()

# Markets where `line` only means something once you know which convention it
# was recorded in. See Bet.line_basis.
BASIS_SENSITIVE_PROPS = {"SPREAD"}
CURRENT_LINE_BASIS = "MARGIN"


def auto_resolvable(bet: Bet, has_game: bool) -> bool:
    """
    Whether this bet could ever settle itself.

    Public because the API reports it per bet, and the UI decides from it
    whether to ask the user to confirm a result by hand. Defined here, beside
    the resolver, so the two can't drift into disagreeing - a bet flagged
    auto-resolvable that the sweep then refuses is a row that sits pending
    forever with nothing prompting anyone to look at it.
    """
    prop = (bet.prop_type or "").upper()
    return has_game and prop not in UNRESOLVABLE_PROPS and _line_basis_ok(bet, prop)


def _line_basis_ok(bet: Bet, prop: str) -> bool:
    if prop not in BASIS_SENSITIVE_PROPS:
        return True
    return (bet.line_basis or "").upper() == CURRENT_LINE_BASIS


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
        from basketball.projection_engine import COMPOSITE_STATS as NBA_COMBOS
        combo = NBA_COMBOS.get(prop.lower())
        stat_col = NBA_PLAYER_STATS.get(prop.lower())
        if not stat_col and not combo:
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
        if combo:
            # PRA and friends: the same columns that were summed to project it.
            return Verdict(None, float(sum(getattr(row, c) or 0 for c in combo)), "")
        return Verdict(None, float(getattr(row, stat_col) or 0), "")

    if prop == "COMBINED_SCORE":
        return Verdict(None, float(game.home_team_score + game.away_team_score), "")

    if prop in ("MONEYLINE", "SPREAD"):
        settle = _moneyline_verdict if prop == "MONEYLINE" else _spread_verdict
        return settle(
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
        # --- Markets that aren't a single column --------------------------
        if prop == NFL_ANYTIME_TD or prop in NFL_COMPOSITE_STATS:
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

            if prop == NFL_ANYTIME_TD:
                # Returned as a COUNT and settled by the normal line
                # comparison, so the market scales: "over 0.5" is anytime,
                # "over 1.5" is two or more. Special-casing it as a yes/no
                # would have settled an over-1.5 bet on whether he scored at
                # all - a win paid on a bet that lost.
                #
                # Passing TDs are excluded to match how books price this: the
                # player has to reach the end zone himself.
                scored = (getattr(row, "rushing_tds", 0) or 0) + \
                         (getattr(row, "receiving_tds", 0) or 0)
                return Verdict(None, float(scored), "")

            # Composite: the same weights used to project it, applied to what
            # actually happened. Defined in one place so a scoring change can
            # never leave projections and settlements disagreeing.
            total = sum(
                weight * (getattr(row, col, 0) or 0)
                for col, weight in NFL_COMPOSITE_STATS[prop].items()
            )
            return Verdict(None, float(total), "")

        if prop in NFL_RATE_STATS:
            # Completion %, yards per carry: this game's ratio. No attempts
            # means no rate - void, not zero.
            num, den, scale = NFL_RATE_STATS[prop][:3]
            row = (db.query(NFLPlayerGameStats)
                   .filter(NFLPlayerGameStats.player_id == bet.nfl_player_id,
                           NFLPlayerGameStats.game_id == game.id).first())
            if row is None:
                return Verdict(BetStatus.VOID, None, "Player did not appear in this game.")
            d = getattr(row, den, 0) or 0
            if not d:
                return Verdict(BetStatus.VOID, None, "No attempts - no rate to settle on.")
            return Verdict(None, round((getattr(row, num, 0) or 0) / d * scale, 2), "")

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

    if prop in ("MONEYLINE", "SPREAD"):
        settle = _moneyline_verdict if prop == "MONEYLINE" else _spread_verdict
        return settle(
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


def _sides(team_id, home_id, away_id, home_score, away_score):
    """
    (this team's score, the opponent's), or None if the bet's team isn't
    playing in the game it's attached to.
    """
    if team_id == home_id:
        return home_score, away_score
    if team_id == away_id:
        return away_score, home_score
    return None


def _moneyline_verdict(bet, team_id, home_id, away_id, home_score, away_score) -> Verdict:
    """
    Moneyline has no line to compare against - it's just "did my team win".
    Direction is ignored: OVER/UNDER is meaningless on a win market, and the UI
    doesn't ask for it.
    """
    sides = _sides(team_id, home_id, away_id, home_score, away_score)
    if sides is None:
        return _pending("Bet's team is not one of the two sides in this game.")
    mine, theirs = sides

    if mine == theirs:
        return Verdict(BetStatus.PUSH, float(mine), "Game ended level.")
    status = BetStatus.WON if mine > theirs else BetStatus.LOST
    return Verdict(status, float(mine), "Moneyline settled on final score.")


def _spread_verdict(bet, team_id, home_id, away_id, home_score, away_score) -> Verdict:
    """
    The actual margin, from this team's point of view: positive means they won
    by that much, negative means they lost by it.

    Returned as a plain value so `_compare_to_line` settles it exactly like
    points or yards. That is the whole reason the engines were changed to
    report margin rather than a book's line - the special case disappears.

    Only reached for bets stamped MARGIN. Anything older predates the two
    sports agreeing on a sign and is turned away in `resolve_bet`.
    """
    sides = _sides(team_id, home_id, away_id, home_score, away_score)
    if sides is None:
        return _pending("Bet's team is not one of the two sides in this game.")
    mine, theirs = sides
    return Verdict(None, float(mine - theirs), "")


# --- Public API -------------------------------------------------------------

# Per-league settlement: (find the bet's game, is it final, what was the
# actual value). Keyed by league id (core/leagues.py); a new league adds an
# entry rather than a branch in resolve_bet.
SETTLERS = {
    "nba": (_nba_game, _nba_final, _nba_actual),
    "nfl": (_nfl_game, _nfl_final, _nfl_actual),
}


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

    if not _line_basis_ok(bet, prop):
        # Placed while NBA and NFL quoted spreads with opposite signs, so the
        # stored line could mean "favoured by 3.5" or "underdog by 3.5" and
        # nothing in the row says which. A 50/50 guess would mark real bets
        # won or lost at random, which is worse than leaving them pending.
        return _pending(
            "Placed before spreads were recorded as a margin, so the sign of "
            "this line is unknown - confirm the result manually."
        )

    settler = SETTLERS.get(leagues.league_id_for_bet(bet))
    if settler is None:
        return _pending(f"Automatic settlement isn't available for {bet.league or bet.sport!r} yet.")
    find_game, is_final, actual = settler
    game = find_game(db, bet)
    if game is None:
        return _pending("No game linked to this bet.")
    if not is_final(game):
        return _pending("Game hasn't finished yet.")
    outcome = actual(db, bet, game, prop)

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
