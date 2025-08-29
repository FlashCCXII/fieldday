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


class PlayerGameStats(Base):
    __tablename__ = "basketball_player_game_stats"

    # This table has no single primary key in the CSV, so we'll create one.
    id = Column(Integer, primary_key=True, autoincrement=True)
    player_id = Column(Integer, ForeignKey("basketball_players.id"), index=True)
    game_id = Column(Integer, ForeignKey("basketball_games.id"), index=True)
    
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
