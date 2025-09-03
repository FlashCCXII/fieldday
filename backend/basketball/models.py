# basketball/models.py
# This version is updated to perfectly match the schema of the final Kaggle CSV dataset.

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    ForeignKey,
    Date,
    Boolean
)
from database.base import Base
from sqlalchemy.orm import relationship


# --- Mapped Database Tables ---

class Team(Base):
    __tablename__ = "basketball_teams"

    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False)
    abbreviation = Column(String, nullable=False, unique=True, index=True)
    nickname = Column(String)
    city = Column(String)
    year_founded = Column(Integer)
    
    home_games = relationship("Game", foreign_keys="[Game.home_team_id]", back_populates="home_team")
    away_games = relationship("Game", foreign_keys="[Game.away_team_id]", back_populates="away_team")
    stats = relationship("PlayerGameStats", back_populates="team")


class Player(Base):
    __tablename__ = "basketball_players"

    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False, index=True)
    first_name = Column(String)
    last_name = Column(String)

    stats = relationship("PlayerGameStats", back_populates="player")

class Game(Base):
    __tablename__ = "basketball_games"
    id = Column(Integer, primary_key=True)
    game_date = Column(Date, nullable=False, index=True)

    home_team_id = Column(Integer, ForeignKey("basketball_teams.id"))
    away_team_id = Column(Integer, ForeignKey("basketball_teams.id"))

    home_team_score = Column(Integer)
    away_team_score = Column(Integer)

    home_team = relationship("Team", foreign_keys=[home_team_id], back_populates="home_games")
    away_team = relationship("Team", foreign_keys=[away_team_id], back_populates="away_games")
    
    stats = relationship("PlayerGameStats", back_populates="game")


class PlayerGameStats(Base):
    __tablename__ = "basketball_player_game_stats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    player_id = Column(Integer, ForeignKey("basketball_players.id"), index=True)
    game_id = Column(Integer, ForeignKey("basketball_games.id"), index=True)
    team_id = Column(Integer, ForeignKey("basketball_teams.id"), index=True) # Which team the player played FOR in this game
    
    is_home = Column(Boolean, default=False)
    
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
    fouls_personal = Column(Integer)
    minutes_played = Column(Float)

    player = relationship("Player", back_populates="stats")
    game = relationship("Game", back_populates="stats")
    team = relationship("Team", back_populates="stats")

