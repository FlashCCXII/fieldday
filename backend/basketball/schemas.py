# backend/basketball/schemas.py
# This file contains all Pydantic models specific to basketball.

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Union

# Import shared models from core
from core.schemas import BreakdownStep, Consistency, Likelihood, MarketLine, ProbabilityLadder, RecentGame

# --- Base Models ---

class NBAPlayerBase(BaseModel):
    id: int
    full_name: str
    model_config = ConfigDict(from_attributes=True)

class NBATeamBase(BaseModel):
    id: int
    full_name: str
    abbreviation: str
    model_config = ConfigDict(from_attributes=True)
    
# --- Projection Response Models ---

class NBAPlayerAnalysis(BaseModel):
    recent_avg: float
    vs_opponent_avg: Union[float, str]
    home_avg: float
    away_avg: float
    games_in_pool: int

class NBAPlayerProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: NBAPlayerAnalysis
    likelihood: Optional[Likelihood] = None
    # The half-point line closest to 50/50 - what the UI headlines - and the
    # full ladder behind it. None for binary markets and empty projections.
    fair_line: Optional[float] = None
    # Posted lines for this player+market (odds/lookup.py); empty when none.
    market_lines: List[MarketLine] = []
    consistency: Optional[Consistency] = None
    ladder: Optional[ProbabilityLadder] = None
    # "How we got here" and the games behind it. None for composite, rate and
    # binary markets, which aren't built as one chain of steps.
    breakdown: Optional[List[BreakdownStep]] = None
    recent_games: Optional[List[RecentGame]] = None

class NBATeamAnalysis(BaseModel):
    recent_avg: Optional[Union[float, str]] = None
    vs_opponent_avg: Optional[Union[float, str]] = None
    home_avg: Optional[float] = None
    away_avg: Optional[float] = None
    games_in_pool: Optional[int] = None
    team_projected_score: Optional[float] = None
    opponent_projected_score: Optional[float] = None
    winner_name: Optional[str] = None

class NBATeamProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: NBATeamAnalysis
    likelihood: Optional[Likelihood] = None

class NBAPlayerProjectionSummary(BaseModel):
    PTS: Optional[float] = None
    REB: Optional[float] = None
    AST: Optional[float] = None
    STL: Optional[float] = None
    BLK: Optional[float] = None
    FGM: Optional[float] = None
    FGA: Optional[float] = None
    three_pm: Optional[float] = Field(None, alias='3PM')
    three_pa: Optional[float] = Field(None, alias='3PA')
    FTM: Optional[float] = None
    FTA: Optional[float] = None
    TOV: Optional[float] = None
    PRA: Optional[float] = None
    PR: Optional[float] = None
    PA: Optional[float] = None
    RA: Optional[float] = None
    STOCKS: Optional[float] = None
    FANTASY: Optional[float] = None
    model_config = ConfigDict(populate_by_name=True)

class NBATeamProjectionSummary(BaseModel):
    TEAM_POINTS: Optional[float] = None
    TEAM_REB: Optional[float] = None
    TEAM_AST: Optional[float] = None
    COMBINED_SCORE: Optional[float] = None
    SPREAD: Optional[float] = None
    MONEYLINE: Optional[str] = None
