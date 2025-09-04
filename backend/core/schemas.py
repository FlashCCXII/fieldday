# core/schemas.py
# This is the final, corrected version of the schemas file.
# It makes the analysis fields optional to fix the validation error.

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Dict, Any, List, Union

# Import enums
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
    player_id: Optional[int] = Field(None, alias='basketball_player_id')
    team_id: Optional[int] = Field(None, alias='basketball_team_id')
    opponent_team_id: Optional[int] = None
    
    prop_type: str # Use string here for flexibility
    line: float
    direction: str
    is_home: bool
    
    model_config = ConfigDict(populate_by_name=True)

class BetOut(BaseModel):
    id: int
    user_id: int
    prop_type: str
    line: float
    direction: str
    status: str
    
    basketball_player_id: Optional[int] = None
    basketball_team_id: Optional[int] = None
    opponent_team_id: Optional[int] = None

    player_name: Optional[str] = None
    team_name: Optional[str] = None
    opponent_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


# --- Models for API Responses ---

class Likelihood(BaseModel):
    percentage: int
    text: str

class PlayerAnalysis(BaseModel):
    recent_avg: float
    vs_opponent_avg: Union[float, str]
    home_avg: float
    away_avg: float
    games_in_pool: int

class PlayerProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: PlayerAnalysis
    likelihood: Optional[Likelihood] = None

class TeamAnalysis(BaseModel):
    # Make all fields optional to handle different prop types
    recent_avg: Optional[Union[float, str]] = None
    vs_opponent_avg: Optional[Union[float, str]] = None
    home_avg: Optional[float] = None
    away_avg: Optional[float] = None
    games_in_pool: Optional[int] = None
    team_projected_score: Optional[float] = None
    opponent_projected_score: Optional[float] = None

class TeamProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: TeamAnalysis
    likelihood: Optional[Likelihood] = None

