# core/models.py
# This file defines the SHARED database schema for the application.
# It now imports the shared Base from database.base.

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    DateTime,
    ForeignKey,
    Enum as SQLAlchemyEnum,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum

# Import the shared Base from our new database/base.py file
from database.base import Base

# --- Enums for shared logic ---
class Sport(enum.Enum):
    BASKETBALL = "BASKETBALL"
    FOOTBALL = "FOOTBALL"
    BASEBALL = "BASEBALL"

class PropType(enum.Enum):
    # Player Props
    POINTS = "PTS"
    REBOUNDS = "REB"
    ASSISTS = "AST"
    STEALS = "STL"
    BLOCKS = "BLK"
    FGM = "FGM"
    FGA = "FGA"
    THREE_POINTERS_MADE = "3PM"
    THREE_POINTERS_ATTEMPTED = "3PA"
    TURNOVERS = "TOV"
    
    # Team Props
    TEAM_POINTS = "TEAM_POINTS"
    TEAM_REB = "TEAM_REB"
    TEAM_AST = "TEAM_AST"
    COMBINED_SCORE = "COMBINED_SCORE"
    SPREAD = "SPREAD" # <-- New Prop Type

class BetDirection(enum.Enum):
    OVER = "OVER"
    UNDER = "UNDER"

class BetStatus(enum.Enum):
    PENDING = "PENDING"
    WON = "WON"
    LOST = "LOST"
    PUSH = "PUSH"

# --- Shared Database Tables ---

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    bets = relationship("Bet", back_populates="user", cascade="all, delete-orphan")

class Bet(Base):
    __tablename__ = "bets"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    sport = Column(SQLAlchemyEnum(Sport), nullable=False, default=Sport.BASKETBALL)
    prop_type = Column(SQLAlchemyEnum(PropType), nullable=False)
    
    # Player or Team specific IDs
    basketball_player_id = Column(Integer, ForeignKey("basketball_players.id"), nullable=True, index=True)
    basketball_team_id = Column(Integer, ForeignKey("basketball_teams.id"), nullable=True, index=True)
    
    # Bet details
    line = Column(Float, nullable=False)
    direction = Column(SQLAlchemyEnum(BetDirection), nullable=False)
    odds = Column(Integer, nullable=True)
    status = Column(SQLAlchemyEnum(BetStatus), nullable=False, default=BetStatus.PENDING)
    created_at = Column(DateTime, server_default=func.now())

    # Relationships
    user = relationship("User", back_populates="bets")
    player = relationship("Player", primaryjoin="Bet.basketball_player_id==Player.id")
    team = relationship("Team", primaryjoin="Bet.basketball_team_id==Team.id")
