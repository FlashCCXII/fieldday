# backend/football/models.py
# This file defines the database schema for all NFL-related data.
# This version is expanded to include detailed player and team stats.

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    ForeignKey,
    Date,
)
from sqlalchemy.orm import relationship
from database.base import Base

class NFLTeam(Base):
    __tablename__ = "nfl_teams"
    id = Column(Integer, primary_key=True, index=True)
    team_abbr = Column(String, unique=True, index=True, nullable=False)
    team_name = Column(String)
    team_conf = Column(String)
    team_division = Column(String)
    team_color = Column(String)
    team_logo_wikipedia = Column(String)

class NFLPlayer(Base):
    __tablename__ = "nfl_players"
    id = Column(String, primary_key=True, index=True) # NFL uses string IDs (gsis_id)
    display_name = Column(String, index=True)
    position = Column(String)
    team_abbr = Column(String, ForeignKey("nfl_teams.team_abbr"))

class NFLGame(Base):
    __tablename__ = "nfl_games"
    id = Column(Integer, primary_key=True, index=True)
    game_id_str = Column(String, unique=True) # The string ID from the source
    season = Column(Integer, index=True)
    week = Column(Integer, index=True)
    game_date = Column(Date)
    home_team_abbr = Column(String, ForeignKey("nfl_teams.team_abbr"))
    away_team_abbr = Column(String, ForeignKey("nfl_teams.team_abbr"))
    home_score = Column(Integer)
    away_score = Column(Integer)
    
    # Relationships
    player_stats = relationship("NFLPlayerGameStats", back_populates="game")
    team_stats = relationship("NFLTeamGameStats", back_populates="game")


class NFLPlayerGameStats(Base):
    __tablename__ = "nfl_player_game_stats"
    id = Column(Integer, primary_key=True, autoincrement=True)
    player_id = Column(String, ForeignKey("nfl_players.id"), index=True)
    game_id = Column(Integer, ForeignKey("nfl_games.id"), index=True)
    # The team the player was on FOR THIS GAME. Without it, home/away can only
    # be inferred from the player's *current* team, which misattributes every
    # game played before a trade and drops games where neither side matches.
    team_abbr = Column(String, index=True)
    # Offensive snaps for this game, from the nflverse snap_counts release.
    # Distinguishes "played but recorded nothing" from a true DNP - without it
    # the only signal is whether a stat was recorded, which conflates the two.
    offense_snaps = Column(Float, default=0)
    
    # Passing Stats
    pass_attempts = Column(Integer, default=0)
    pass_completions = Column(Integer, default=0)
    passing_yards = Column(Float, default=0)
    passing_tds = Column(Integer, default=0)
    interceptions = Column(Float, default=0)
    longest_pass = Column(Integer, default=0)
    
    # Rushing Stats
    rushing_attempts = Column(Integer, default=0)
    rushing_yards = Column(Float, default=0)
    rushing_tds = Column(Integer, default=0)
    longest_rush = Column(Integer, default=0)
    
    # Receiving Stats
    # Targets are a better volume signal than receptions for a receiver: they
    # measure opportunity rather than opportunity plus the quarterback's
    # accuracy, so they hold up through a bad passing day.
    targets = Column(Integer, default=0)
    receptions = Column(Integer, default=0)
    receiving_yards = Column(Float, default=0)
    receiving_tds = Column(Integer, default=0)
    longest_reception = Column(Integer, default=0)
    
    # Kicking. Kickers were excluded from the seed entirely until now - they
    # take no offensive snaps, so every filter built around snap counts dropped
    # them. Their markets are also the clearest case for position-scoped props:
    # nobody wants FGM on a wide receiver's card.
    field_goals_made = Column(Integer, default=0)
    field_goals_attempted = Column(Integer, default=0)
    extra_points_made = Column(Integer, default=0)
    extra_points_attempted = Column(Integer, default=0)

    # Other
    fumbles_lost = Column(Float, default=0)
    
    # Relationships
    game = relationship("NFLGame", back_populates="player_stats")
    player = relationship("NFLPlayer")

class NFLTeamGameStats(Base):
    __tablename__ = "nfl_team_game_stats"
    id = Column(Integer, primary_key=True, autoincrement=True)
    team_id = Column(Integer, ForeignKey("nfl_teams.id"), index=True)
    game_id = Column(Integer, ForeignKey("nfl_games.id"), index=True)

    # Offensive Stats
    points_for = Column(Integer, default=0)
    total_yards = Column(Integer, default=0)
    passing_yards = Column(Integer, default=0)
    rushing_yards = Column(Integer, default=0)
    
    # Defensive Stats
    points_against = Column(Integer, default=0)
    yards_allowed = Column(Integer, default=0)
    passing_yards_allowed = Column(Integer, default=0)
    rushing_yards_allowed = Column(Integer, default=0)
    sacks = Column(Float, default=0)
    interceptions_forced = Column(Integer, default=0)
    
    # Relationships
    game = relationship("NFLGame", back_populates="team_stats")
    team = relationship("NFLTeam")

