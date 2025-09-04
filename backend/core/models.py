# core/models.py
# This version adds MONEYLINE to the PropType enum.

import enum
from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey,
    Enum as SQLAlchemyEnum
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database.base import Base

# --- Enums for shared logic ---
class Sport(enum.Enum):
    BASKETBALL = "BASKETBALL"

class PropType(enum.Enum):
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
    TEAM_POINTS = "TEAM_POINTS"
    TEAM_REB = "TEAM_REB"
    TEAM_AST = "TEAM_AST"
    COMBINED_SCORE = "COMBINED_SCORE"
    SPREAD = "SPREAD"
    MONEYLINE = "MONEYLINE" # <-- New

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
    
    basketball_player_id = Column(Integer, ForeignKey("basketball_players.id"), nullable=True, index=True)
    basketball_team_id = Column(Integer, ForeignKey("basketball_teams.id"), nullable=True, index=True)
    
    line = Column(Float, nullable=False)
    direction = Column(SQLAlchemyEnum(BetDirection), nullable=False)
    odds = Column(Integer, nullable=True)
    status = Column(SQLAlchemyEnum(BetStatus), nullable=False, default=BetStatus.PENDING)
    created_at = Column(DateTime, server_default=func.now())
    
    user = relationship("User", back_populates="bets")

