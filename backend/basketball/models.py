# basketball/models.py
# This version adds the new TeamGameStats table.

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    ForeignKey,
    Date,
    Boolean
)
from sqlalchemy.orm import relationship
from database.base import Base

# --- Mapped Database Tables ---

class Team(Base):
    __tablename__ = "basketball_teams"
    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False)
    abbreviation = Column(String, nullable=False, unique=True, index=True)
    nickname = Column(String)
    city = Column(String)
    year_founded = Column(Integer)

class Player(Base):
    __tablename__ = "basketball_players"
    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False, index=True)
    first_name = Column(String)
    last_name = Column(String)

class Game(Base):
    __tablename__ = "basketball_games"
    id = Column(Integer, primary_key=True)
    game_date = Column(Date, nullable=False, index=True)
    home_team_id = Column(Integer, ForeignKey("basketball_teams.id"))
    away_team_id = Column(Integer, ForeignKey("basketball_teams.id"))
    home_team_score = Column(Integer)
    away_team_score = Column(Integer)

    home_team = relationship("Team", foreign_keys=[home_team_id])
    away_team = relationship("Team", foreign_keys=[away_team_id])
    
    # Relationship to player stats
    player_stats = relationship("PlayerGameStats", back_populates="game")
    # Relationship to team stats
    team_stats = relationship("TeamGameStats", back_populates="game")


class PlayerGameStats(Base):
    __tablename__ = "basketball_player_game_stats"
    id = Column(Integer, primary_key=True, autoincrement=True)
    player_id = Column(Integer, ForeignKey("basketball_players.id"), index=True)
    game_id = Column(Integer, ForeignKey("basketball_games.id"), index=True)
    team_id = Column(Integer, ForeignKey("basketball_teams.id"), index=True) # Team player was on for this game
    
    points = Column(Integer)
    rebounds = Column(Integer)
    assists = Column(Integer)
    steals = Column(Integer)
    blocks = Column(Integer)
    turnovers = Column(Integer)
    field_goals_attempted = Column(Integer)
    field_goals_made = Column(Integer)
    three_pointers_attempted = Column(Integer)
    three_pointers_made = Column(Integer)
    free_throws_attempted = Column(Integer)
    free_throws_made = Column(Integer)
    minutes_played = Column(Integer)

    game = relationship("Game", back_populates="player_stats")
    player = relationship("Player")
    team = relationship("Team")

# --- NEW: Table for Team-level Game Stats ---
class TeamGameStats(Base):
    __tablename__ = 'basketball_team_game_stats'
    id = Column(Integer, primary_key=True, autoincrement=True) # Added autoincrement=True
    team_id = Column(Integer, ForeignKey('basketball_teams.id'))
    game_id = Column(Integer, ForeignKey('basketball_games.id'))
    points = Column(Integer)
    opponent_points = Column(Integer)
    assists = Column(Integer)
    rebounds = Column(Integer)
    blocks = Column(Integer)
    steals = Column(Integer)
    field_goals_attempted = Column(Integer)
    field_goals_made = Column(Integer)
    three_pointers_attempted = Column(Integer)
    three_pointers_made = Column(Integer)
    free_throws_attempted = Column(Integer)
    free_throws_made = Column(Integer)
    turnovers = Column(Integer)

    # --- THE FIX: Add the missing relationship back to the Game model ---
    game = relationship("Game", back_populates="team_stats")

