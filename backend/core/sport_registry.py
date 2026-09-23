# backend/core/sport_registry.py
#
# One place that answers "for this sport, which table holds teams / players /
# games, and which column holds the display name".
#
# This exists because the same bug kept recurring in a different shape: NBA and
# NFL team ids overlap almost entirely (ESPN NBA ids run 1-30, nflverse team
# ids 1-32), so any code that looks up a team id without first branching on the
# bet's sport gets a plausible-looking row from the wrong league. The bet
# history screen was rendering NBA team names on NFL bets for exactly this
# reason - the opponent lookup queried basketball_teams first and only fell
# through to nfl_teams when that returned nothing, which it almost never did.
#
# Anything that resolves an id to a name should go through here rather than
# querying a table directly.

from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from basketball.models import Game, Player, Team
from football.models import NFLGame, NFLPlayer, NFLTeam

from .models import Sport


@dataclass(frozen=True)
class SportTables:
    team_model: type
    player_model: type
    game_model: type
    team_name_attr: str
    player_name_attr: str
    team_abbr_attr: str
    # Games store their two sides differently: NBA by team id, NFL by team
    # abbreviation. Callers that need both sides read these.
    game_home_attr: str
    game_away_attr: str
    game_home_score_attr: str
    game_away_score_attr: str
    # What the game's side columns contain: "id" or "abbr".
    game_side_key: str


REGISTRY = {
    Sport.BASKETBALL: SportTables(
        team_model=Team,
        player_model=Player,
        game_model=Game,
        team_name_attr="full_name",
        player_name_attr="full_name",
        team_abbr_attr="abbreviation",
        game_home_attr="home_team_id",
        game_away_attr="away_team_id",
        game_home_score_attr="home_team_score",
        game_away_score_attr="away_team_score",
        game_side_key="id",
    ),
    Sport.FOOTBALL: SportTables(
        team_model=NFLTeam,
        player_model=NFLPlayer,
        game_model=NFLGame,
        team_name_attr="team_name",
        player_name_attr="display_name",
        team_abbr_attr="team_abbr",
        game_home_attr="home_team_abbr",
        game_away_attr="away_team_abbr",
        game_home_score_attr="home_score",
        game_away_score_attr="away_score",
        game_side_key="abbr",
    ),
}

# The league identifiers the HTTP API uses, mapped to the internal enum.
LEAGUE_TO_SPORT = {
    "nba": Sport.BASKETBALL,
    "nfl": Sport.FOOTBALL,
}

# The same tables keyed by LEAGUE, which is what code should key on (see
# core/leagues.py): once CFB exists, Sport.FOOTBALL no longer identifies a
# table set. Leagues added later register here.
LEAGUE_TABLES = {league: REGISTRY[sport] for league, sport in LEAGUE_TO_SPORT.items()}


def tables_for(key) -> SportTables:
    """Tables for a league id ("nfl") or, for legacy callers, a Sport."""
    table = LEAGUE_TABLES.get(key) if isinstance(key, str) else REGISTRY.get(key)
    if table is None:
        raise ValueError(f"No table mapping registered for {key!r}")
    return table


def team_name(db: Session, sport: Sport, team_id) -> Optional[str]:
    """Display name for a team id, looked up in the CORRECT league's table."""
    if team_id is None:
        return None
    t = tables_for(sport)
    row = db.query(t.team_model).filter(t.team_model.id == team_id).first()
    return getattr(row, t.team_name_attr, None) if row else None


def player_name(db: Session, sport: Sport, player_id) -> Optional[str]:
    if player_id is None:
        return None
    t = tables_for(sport)
    row = db.query(t.player_model).filter(t.player_model.id == player_id).first()
    return getattr(row, t.player_name_attr, None) if row else None


def team_name_by_abbr(db: Session, sport: Sport, abbr: str) -> Optional[str]:
    if not abbr:
        return None
    t = tables_for(sport)
    row = (
        db.query(t.team_model)
        .filter(getattr(t.team_model, t.team_abbr_attr) == abbr)
        .first()
    )
    return getattr(row, t.team_name_attr, None) if row else None
