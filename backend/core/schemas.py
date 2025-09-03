# core/schemas.py
# This file contains Pydantic models for data validation and serialization.

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Dict, Any, List
from .models import PropType, BetDirection, BetStatus

# --- Base Models for Database Objects ---

class PlayerBase(BaseModel):
    id: int
    full_name: str
    model_config = ConfigDict(from_attributes=True)

class TeamBase(BaseModel):
    id: int
    full_name: str
    abbreviation: str
    model_config = ConfigDict(from_attributes=True)

# --- Models for Users and Authentication ---

class UserCreate(BaseModel):
    email: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    email: Optional[str] = None

# --- Models for Bet Tracking ---

class BetCreate(BaseModel):
    """Schema for data sent FROM the frontend TO create a bet."""
    basketball_player_id: int
    basketball_game_id: Optional[int] = None
    prop_type: PropType
    line: float
    direction: BetDirection
    odds: Optional[int] = None

class BetOut(BaseModel):
    """Schema for data sent FROM the backend TO the frontend."""
    id: int
    basketball_player_id: int
    prop_type: PropType
    line: float
    direction: BetDirection
    status: BetStatus
    player_name: Optional[str] = None
    opponent_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


# --- Models for API Responses ---

class Analysis(BaseModel):
    recent_avg: float
    vs_opponent_avg: Any # Can be float or "N/A"
    games_in_pool: int

class ProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: Analysis
