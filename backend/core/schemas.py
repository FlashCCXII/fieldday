# core/schemas.py
# This file contains Pydantic models for data validation and serialization.
# This version updates the analysis schema for spread projections.

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Dict, Any, List, Union
from .models import PropType, BetDirection, BetStatus # Import enums

# --- Base Models ---
class PlayerBase(BaseModel):
    id: int
    full_name: str
    model_config = ConfigDict(from_attributes=True)

class TeamBase(BaseModel):
    id: int
    full_name: str
    abbreviation: str
    model_config = ConfigDict(from_attributes=True)

# --- Users and Authentication ---
class UserCreate(BaseModel):
    email: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    email: Optional[str] = None

# --- Bet Tracking ---
class BetCreate(BaseModel):
    player_id: Optional[int] = Field(None, alias='basketball_player_id')
    team_id: Optional[int] = Field(None, alias='basketball_team_id')
    prop_type: str
    line: float
    direction: str
    odds: Optional[int] = None
    model_config = ConfigDict(populate_by_name=True, extra='ignore')

class BetOut(BaseModel):
    id: int
    basketball_player_id: Optional[int] = None
    basketball_team_id: Optional[int] = None
    prop_type: str
    line: float
    direction: str
    status: str
    player_name: Optional[str] = None
    team_name: Optional[str] = None
    opponent_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)

# --- Projections ---
class PlayerAnalysis(BaseModel):
    recent_avg: float
    vs_opponent_avg: Union[float, str]
    home_avg: Union[float, str]
    away_avg: Union[float, str]
    games_in_pool: int

class PlayerProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: PlayerAnalysis

class TeamAnalysis(BaseModel):
    recent_avg: Union[float, str]
    vs_opponent_avg: Union[float, str]
    # --- New optional fields for spread projections ---
    team_projected_score: Optional[float] = None
    opponent_projected_score: Optional[float] = None
    games_in_pool: int

class TeamProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: TeamAnalysis
