# backend/core/defense.py
#
# "How good is the defence we're facing, in the category that matters?"
#
# Until now nothing in the player projections asked that. The `vs_opponent`
# term looks like it does, but it uses the PLAYER'S OWN history against that
# franchise - in the NFL, up to four meetings spread over five years, against a
# defence that has since changed coordinator and personnel. A back facing a
# unit that has held everyone under 50 yards for a month got no adjustment for
# it at all unless he happened to have faced them before.
#
# Everything here is read-only and `as_of`-aware, so the backtest can rebuild a
# defence's form as it looked before a given game without leaking the result.
#
# Where the numbers come from
# ---------------------------
#   NFL  nfl_team_game_stats already stores explicit allowed columns
#        (points_against, rushing_yards_allowed, ...). Direct lookup.
#   NBA  basketball_team_game_stats has no "rebounds allowed" column - but the
#        OPPONENT'S ROW in the same game is exactly that. Joining a team's
#        games to the other side's rows gives what they conceded in every
#        category, which removes a limitation the team engine had documented as
#        unfixable.
#
# The league baseline is the average of the same column across all team-games
# in the window. For the NBA that works out neatly: league-average points
# scored and league-average points allowed are the same number.

import time
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from basketball.models import Game, TeamGameStats
from football.models import NFLGame, NFLTeam, NFLTeamGameStats

# --- Stat -> defensive category maps ---------------------------------------
#
# Several player stats share a category: a defence that concedes passing yards
# concedes them to receivers too, so receptions and receiving yards both key
# off passing_yards_allowed. Anything absent from these maps gets no
# adjustment rather than a guessed one.

NFL_PLAYER_DEFENSE_COLUMN = {
    "rushing_yards": "rushing_yards_allowed",
    "rushing_attempts": "rushing_yards_allowed",
    "rushing_tds": "rushing_yards_allowed",
    "longest_rush": "rushing_yards_allowed",
    "passing_yards": "passing_yards_allowed",
    "pass_attempts": "passing_yards_allowed",
    "pass_completions": "passing_yards_allowed",
    "passing_tds": "passing_yards_allowed",
    "longest_pass": "passing_yards_allowed",
    "receiving_yards": "passing_yards_allowed",
    "receptions": "passing_yards_allowed",
    "targets": "passing_yards_allowed",
    "receiving_tds": "passing_yards_allowed",
    "longest_reception": "passing_yards_allowed",
    # A quarterback throws more picks against a ball-hawking secondary.
    "interceptions": "interceptions_forced",
    # fumbles_lost has no defensive counterpart in the schema, and forced
    # fumbles are close to random anyway. Left unadjusted.
}

# For TEAM markets the relevant opponent quality flips depending on which side
# of the ball the market is about. Projecting the points a team SCORES needs
# the opponent's defence; projecting the points it ALLOWS needs the opponent's
# offence. Getting this backwards would push every defensive market the wrong
# way, so the inversion is explicit rather than implied.
NFL_TEAM_DEFENSE_COLUMN = {
    "points_for": "points_against",
    "total_yards": "yards_allowed",
    "passing_yards": "passing_yards_allowed",
    "rushing_yards": "rushing_yards_allowed",
    "points_against": "points_for",
    "yards_allowed": "total_yards",
    "passing_yards_allowed": "passing_yards",
    "rushing_yards_allowed": "rushing_yards",
    # sacks and interceptions_forced depend on the opponent's pass protection
    # and ball security, neither of which is a column we store.
}

NBA_DEFENSE_COLUMN = {
    "points": "points",
    "rebounds": "rebounds",
    "assists": "assists",
    "field_goals_made": "field_goals_made",
    "field_goals_attempted": "field_goals_attempted",
    "three_pointers_made": "three_pointers_made",
    "three_pointers_attempted": "three_pointers_attempted",
    "free_throws_made": "free_throws_made",
    "free_throws_attempted": "free_throws_attempted",
    # A player's turnovers rise against a defence that forces them, and his
    # steals come from the turnovers the opposition commits - so both key off
    # the same column.
    "turnovers": "turnovers",
    "steals": "turnovers",
    # More shots faced means more chances to block one.
    "blocks": "field_goals_attempted",
}

# League averages move slowly; a defence's recent form moves weekly. A short
# TTL keeps the app fresh enough after a reseed without re-running these
# aggregates on every projection - the backtest fires thousands of them.
_CACHE: dict = {}
_TTL_SECONDS = 600


def _cached(key, producer):
    now = time.time()
    hit = _CACHE.get(key)
    if hit is not None and now - hit[0] < _TTL_SECONDS:
        return hit[1]
    value = producer()
    _CACHE[key] = (now, value)
    return value


def clear_cache():
    """Used by tests, and after a reseed."""
    _CACHE.clear()


def _as_of_key(as_of):
    # None means "now", which must not be cached forever - bucket it by hour.
    if as_of is None:
        return ("now", int(time.time() // 3600))
    return ("at", as_of.isoformat() if hasattr(as_of, "isoformat") else str(as_of))


# --- NFL --------------------------------------------------------------------

# nfl_team_game_stats DECLARES yards_allowed / passing_yards_allowed /
# rushing_yards_allowed but the seeder never writes them - its column list is
# team_id, game_id, points_for, points_against, total_yards, passing_yards,
# rushing_yards, sacks, interceptions_forced. Those three have been NULL for
# every row ever loaded.
#
# The seeder now populates them (see data_seeder.load_team_stats), but this
# derives them from the opponent's row regardless, for two reasons: it works
# against a database seeded before that fix, and it cannot drift out of sync
# with the column it's supposed to mirror. Same approach as the NBA path.
_NFL_DERIVE_FROM_OPPONENT = {
    "yards_allowed": "total_yards",
    "passing_yards_allowed": "passing_yards",
    "rushing_yards_allowed": "rushing_yards",
}


def nfl_allowed(db: Session, team_id: int, column: str, games: int, as_of=None):
    """
    The last `games` values of `column` for one team, most recent first.

    Returns [] when there is genuinely nothing - callers must treat that as
    "unknown", NOT as "league average". An empty list silently becoming a
    neutral 1.0 multiplier is exactly how the first NFL defence sweep came back
    identical across every parameter setting.
    """
    source = _NFL_DERIVE_FROM_OPPONENT.get(column)

    def load_direct():
        q = (
            db.query(getattr(NFLTeamGameStats, column))
            .join(NFLGame, NFLTeamGameStats.game_id == NFLGame.id)
            .filter(NFLTeamGameStats.team_id == team_id)
        )
        if as_of is not None:
            q = q.filter(NFLGame.game_date < as_of)
        return [r[0] for r in q.order_by(desc(NFLGame.game_date)).limit(games).all()]

    def load_from_opponent():
        gq = (
            db.query(NFLTeamGameStats.game_id)
            .join(NFLGame, NFLTeamGameStats.game_id == NFLGame.id)
            .filter(NFLTeamGameStats.team_id == team_id)
        )
        if as_of is not None:
            gq = gq.filter(NFLGame.game_date < as_of)
        game_ids = [r[0] for r in gq.order_by(desc(NFLGame.game_date)).limit(games).all()]
        if not game_ids:
            return []
        rows = (
            db.query(getattr(NFLTeamGameStats, source))
            .join(NFLGame, NFLTeamGameStats.game_id == NFLGame.id)
            .filter(
                NFLTeamGameStats.game_id.in_(game_ids),
                NFLTeamGameStats.team_id != team_id,
            )
            .order_by(desc(NFLGame.game_date))
            .all()
        )
        return [r[0] for r in rows]

    return _cached(
        ("nfl_allowed", team_id, column, games, _as_of_key(as_of)),
        load_from_opponent if source else load_direct,
    )


def nfl_league_average(db: Session, column: str, as_of=None, lookback_days: int = 400):
    """
    League-wide average of `column` per team-game.

    Bounded to roughly a season: rushing volume and scoring drift over time, so
    a defence should be compared to its own era rather than to a five-year
    blend.
    """
    # League-wide, "average yards allowed" equals "average yards gained", so
    # the baseline reads the populated offensive column either way.
    source = _NFL_DERIVE_FROM_OPPONENT.get(column, column)

    def load():
        cutoff_hi = as_of or date.today()
        cutoff_lo = cutoff_hi - timedelta(days=lookback_days)
        q = (
            db.query(func.avg(getattr(NFLTeamGameStats, source)))
            .join(NFLGame, NFLTeamGameStats.game_id == NFLGame.id)
            .filter(NFLGame.game_date < cutoff_hi, NFLGame.game_date >= cutoff_lo)
        )
        value = q.scalar()
        return float(value) if value else None

    return _cached(("nfl_league", column, _as_of_key(as_of), lookback_days), load)


def nfl_team_id_for_abbr(db: Session, abbr: str) -> Optional[int]:
    return _cached(
        ("nfl_team_id", abbr),
        lambda: db.query(NFLTeam.id).filter(NFLTeam.team_abbr == abbr).scalar(),
    )


# --- NBA --------------------------------------------------------------------

def nba_allowed(db: Session, team_id: int, column: str, games: int, as_of=None):
    """
    What a team CONCEDED in `column` over its last `games`.

    basketball_team_game_stats has no allowed columns, so this reads the other
    side's row from each of the team's games. Two queries rather than a
    self-join, because the first result is small (at most `games` ids) and the
    join plan on a self-referencing table was the slower of the two.
    """
    def load():
        gq = (
            db.query(TeamGameStats.game_id)
            .join(Game, TeamGameStats.game_id == Game.id)
            .filter(TeamGameStats.team_id == team_id)
        )
        if as_of is not None:
            gq = gq.filter(Game.game_date < as_of)
        game_ids = [r[0] for r in gq.order_by(desc(Game.game_date)).limit(games).all()]
        if not game_ids:
            return []

        rows = (
            db.query(getattr(TeamGameStats, column))
            .join(Game, TeamGameStats.game_id == Game.id)
            .filter(
                TeamGameStats.game_id.in_(game_ids),
                TeamGameStats.team_id != team_id,
            )
            .order_by(desc(Game.game_date))
            .all()
        )
        return [r[0] for r in rows]

    return _cached(("nba_allowed", team_id, column, games, _as_of_key(as_of)), load)


def nba_league_average(db: Session, column: str, as_of=None, lookback_days: int = 400):
    """
    League-wide average of `column` per team-game.

    Doubles as the "allowed" baseline: across the whole league, average points
    scored and average points conceded are the same number.
    """
    def load():
        cutoff_hi = as_of or date.today()
        cutoff_lo = cutoff_hi - timedelta(days=lookback_days)
        value = (
            db.query(func.avg(getattr(TeamGameStats, column)))
            .join(Game, TeamGameStats.game_id == Game.id)
            .filter(Game.game_date < cutoff_hi, Game.game_date >= cutoff_lo)
            .scalar()
        )
        return float(value) if value else None

    return _cached(("nba_league", column, _as_of_key(as_of), lookback_days), load)
