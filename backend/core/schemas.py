# core/schemas.py
# This file contains Pydantic models for data validation and serialization.

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Dict, Any, List
from .models import PropType, BetDirection, BetStatus # Import enums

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

# --- New Models for Users and Authentication ---

class UserCreate(BaseModel):
    email: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    email: Optional[str] = None

# --- New Models for Bet Tracking ---

class BetCreate(BaseModel):
    player_id: int = Field(..., alias='basketball_player_id')
    game_id: Optional[int] = Field(None, alias='basketball_game_id')
    
    prop_type: PropType
    line: float
    direction: BetDirection
    odds: Optional[int] = None
    
    model_config = ConfigDict(populate_by_name=True)

class BetBase(BetCreate):
    id: int
    user_id: int
    status: BetStatus
    
    # --- FIX: Add fields to hold the full names for display ---
    player_name: Optional[str] = None
    opponent_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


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
