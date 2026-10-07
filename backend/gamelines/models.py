"""
Generic teams and games, one row per (league, external id).

Two rules learned the hard way elsewhere in this codebase:

1. NEVER truncate these tables. Seeders upsert on (league, ext_id), so a
   row's `id` is stable for ever - which matters because bets reference games
   by that id (bets.game_ref). The NFL seeder had to be changed to derive
   deterministic ids after a reseed renumbered games under existing bets.
2. No foreign keys from here into anything, and none from bets into here -
   TRUNCATE ... CASCADE once wiped the user's bet history as collateral.

Market lines are stored in ONE convention regardless of source:
`market_home_margin` is the HOME side's expected margin, positive when home
is favoured (nflverse's convention, and what the NFL game-lines code already
reads). Each source converts on the way in; see gamelines/cfb_source.py for
why CFBD's sign isn't trusted blindly.
"""
from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, Integer, String,
                        UniqueConstraint)

from database.base import Base


class LeagueTeam(Base):
    __tablename__ = "league_teams"
    __table_args__ = (UniqueConstraint("league", "ext_id", name="uq_league_teams_ext"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    league = Column(String, nullable=False, index=True)
    ext_id = Column(String, nullable=False)
    name = Column(String, nullable=False)          # "Alabama"
    abbr = Column(String, nullable=True)           # "ALA"
    mascot = Column(String, nullable=True)
    conference = Column(String, nullable=True)
    classification = Column(String, nullable=True)  # CFB: fbs / fcs / ii / iii
    color = Column(String, nullable=True)
    alt_color = Column(String, nullable=True)
    logo_url = Column(String, nullable=True)


class LeagueGame(Base):
    __tablename__ = "league_games"
    __table_args__ = (UniqueConstraint("league", "ext_id", name="uq_league_games_ext"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    league = Column(String, nullable=False, index=True)
    ext_id = Column(String, nullable=False)
    season = Column(Integer, nullable=False, index=True)
    week = Column(Integer, nullable=True)
    season_type = Column(String, nullable=True)     # regular / postseason
    start_time = Column(DateTime(timezone=True), nullable=True)
    game_date = Column(Date, nullable=False, index=True)
    neutral_site = Column(Boolean, default=False)
    conference_game = Column(Boolean, default=False)

    # league_teams.id - plain integers, not FKs (see module docstring).
    home_team_id = Column(Integer, nullable=False, index=True)
    away_team_id = Column(Integer, nullable=False, index=True)
    home_score = Column(Integer, nullable=True)     # NULL = not played yet
    away_score = Column(Integer, nullable=True)
    completed = Column(Boolean, default=False)

    # Posted lines, HOME-positive (see module docstring).
    market_home_margin = Column(Float, nullable=True)
    market_total = Column(Float, nullable=True)
    market_provider = Column(String, nullable=True)

    # How the result was reached: "REG", "OT", "SO" (NHL), "ET", "PEN"
    # (soccer cups). Soccer markets settle on 90 minutes, so the 90' score is
    # kept separately; NULL means "same as the final score".
    decided_in = Column(String, nullable=True)
    home_score_reg = Column(Integer, nullable=True)
    away_score_reg = Column(Integer, nullable=True)
    # Source-specific extras: MLB probable pitchers, competition stage...
    extra = Column(JSON, nullable=True)


class LeaguePlayer(Base):
    """A player in a league-generic league (NHL, MLB, soccer)."""
    __tablename__ = "league_players"
    __table_args__ = (UniqueConstraint("league", "ext_id", name="uq_league_players_ext"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    league = Column(String, nullable=False, index=True)
    ext_id = Column(String, nullable=False)
    name = Column(String, nullable=False)
    position = Column(String, nullable=True)        # league's own codes: C/LW/RW/D/G, P/C/1B/OF...
    team_id = Column(Integer, nullable=True, index=True)   # current team (league_teams.id)
    headshot_url = Column(String, nullable=True)


class LeaguePlayerGameStat(Base):
    """
    One player's line in one game. `stats` holds the league's own stat keys
    (gamelines/props.MARKETS says which markets read which keys), so a new
    sport is a dict of numbers, not a new table.
    """
    __tablename__ = "league_player_game_stats"
    __table_args__ = (UniqueConstraint("league", "game_id", "player_id", name="uq_league_pgs"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    league = Column(String, nullable=False, index=True)
    game_id = Column(Integer, nullable=False, index=True)      # league_games.id
    player_id = Column(Integer, nullable=False, index=True)    # league_players.id
    team_id = Column(Integer, nullable=False, index=True)      # team he played FOR that game
    usage = Column(Float, nullable=True)        # minutes / TOI / plate appearances / batters faced
    starter = Column(Boolean, nullable=True)
    stats = Column(JSON, nullable=False)
