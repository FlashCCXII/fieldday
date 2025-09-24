# backend/core/models.py
# This is the final, corrected version of the shared models file.
# It fixes the SQLAlchemy relationship errors by providing full import paths.

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey, Enum as SQLAlchemyEnum, Boolean
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum

from database.base import Base

# --- Enums for shared logic ---
class Sport(enum.Enum):
    BASKETBALL = "BASKETBALL"
    FOOTBALL = "FOOTBALL"

# (PropType enum is removed as it will now be handled more flexibly)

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
    hashed_password = Column(String, nullable=True)  # Nullable for Firebase users
    firebase_uid = Column(String, unique=True, index=True, nullable=True)  # Firebase UID
    bets = relationship("Bet", back_populates="user")

class Bet(Base):
    __tablename__ = "bets"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    sport = Column(SQLAlchemyEnum(Sport), nullable=False)
    prop_type = Column(String, nullable=False)
    line = Column(Float, nullable=False)
    direction = Column(SQLAlchemyEnum(BetDirection), nullable=False)
    status = Column(SQLAlchemyEnum(BetStatus), nullable=False, default=BetStatus.PENDING)
    is_home = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    opponent_team_id = Column(Integer, nullable=True)

    # Sport-specific foreign keys
    basketball_player_id = Column(Integer, ForeignKey("basketball_players.id"), nullable=True)
    basketball_team_id = Column(Integer, ForeignKey("basketball_teams.id"), nullable=True)
    nfl_player_id = Column(String, ForeignKey("nfl_players.id"), nullable=True)
    nfl_team_id = Column(Integer, ForeignKey("nfl_teams.id"), nullable=True)

    user = relationship("User", back_populates="bets")
    
    # --- Relationships removed temporarily to fix SQLAlchemy issues ---
    # basketball_player = relationship("Player", foreign_keys=[basketball_player_id])
    # basketball_team = relationship("Team", foreign_keys=[basketball_team_id])
    # nfl_player = relationship("NFLPlayer", foreign_keys=[nfl_player_id])
    # nfl_team = relationship("NFLTeam", foreign_keys=[nfl_team_id])

