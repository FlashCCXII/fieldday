# backend/core/schemas.py
# This file now contains only the shared data models for the application.

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List

from .models import BetDirection, BetStatus, Sport

# --- User and Authentication Models ---
# Note: User authentication is now handled by Firebase

# --- Generic Bet Tracking Models ---

class BetCreate(BaseModel):
    sport: Sport
    prop_type: str
    line: float
    direction: BetDirection
    is_home: bool
    opponent_team_id: int

    # Sport-specific IDs are optional
    basketball_player_id: Optional[int] = Field(None)
    basketball_team_id: Optional[int] = Field(None)
    nfl_player_id: Optional[str] = Field(None)
    nfl_team_id: Optional[int] = Field(None)
    
    model_config = ConfigDict(populate_by_name=True)

class BetOut(BaseModel):
    id: int
    user_id: int
    sport: Sport
    prop_type: str
    line: float
    direction: BetDirection
    status: BetStatus
    
    player_name: Optional[str] = None
    team_name: Optional[str] = None
    opponent_name: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

# --- Generic Projection Models ---

class Likelihood(BaseModel):
    percentage: int
    text: str

