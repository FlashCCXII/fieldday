# backend/football/schemas.py
# This file contains all Pydantic models specific to football.

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Union

# Import shared models from core
from core.schemas import BreakdownStep, Consistency, Likelihood, MarketLine, ProbabilityLadder, RecentGame


# --- Base Models ---

class NFLTeamBase(BaseModel):
    id: int
    team_abbr: str
    team_name: str
    team_conf: Optional[str] = None
    team_division: Optional[str] = None
    team_color: Optional[str] = None
    team_logo_wikipedia: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class NFLPlayerBase(BaseModel):
    id: str
    display_name: str
    position: Optional[str] = None
    team_abbr: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


# --- Projection Response Models ---

class NFLPlayerAnalysis(BaseModel):
    recent_avg: float
    vs_opponent_avg: Union[float, str]
    home_avg: float
    away_avg: float
    games_in_pool: int

    # --- availability -----------------------------------------------------
    #
    # These MUST be declared here to reach the caller. Pydantic drops unknown
    # keys silently, so the engine can set them, the tests can assert on the
    # engine's dict, and the API can still serve None for every player - with
    # nothing anywhere reporting a problem. That is how `yards_allowed` stayed
    # empty on every row for months.
    #
    # Optional with None defaults because the NBA path and any cached response
    # predating this field legitimately have no value. None means "no
    # designation on the report", which is the normal case and is NOT the same
    # as confirmed healthy.
    availability_status: Optional[str] = None
    availability_multiplier: Optional[float] = None
    is_unavailable: Optional[bool] = False

    # --- role (football/roles.py) -------------------------------------------
    # role_changed: his current role (starter/backup) differs from most of the
    # games the projection is built from - a promoted backup QB, say. Top
    # Picks holds those QBs out (main.get_top_picks).
    current_role: Optional[str] = None
    role_changed: Optional[bool] = None
    # Projected from his starter games because he was mostly a backup lately
    # (NFLProjectionConfig.qb_starter_lookback).
    qb_lookback: Optional[bool] = None


class DefenseContext(BaseModel):
    text: str
    rank: int
    of: int
    games: int
    per_game: float
    group: str
    stat: str
    adjusted_note: Optional[str] = None


class NFLPlayerProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: NFLPlayerAnalysis
    likelihood: Optional[Likelihood] = None
    # The half-point line closest to 50/50 - what the UI headlines - and the
    # full ladder behind it. None for binary markets and empty projections.
    fair_line: Optional[float] = None
    # Posted lines for this player+market (odds/lookup.py); empty when none.
    market_lines: List[MarketLine] = []
    consistency: Optional[Consistency] = None
    ladder: Optional[ProbabilityLadder] = None
    # "Allows the 4th-most receiving yards to WRs (last 6 games)" - see
    # football/defense_vs_position.context. None when there's too little data.
    defense_context: Optional[DefenseContext] = None
    # "How we got here" and the games behind it. None for composite, rate and
    # binary markets, which aren't built as one chain of steps.
    breakdown: Optional[List[BreakdownStep]] = None
    recent_games: Optional[List[RecentGame]] = None


class NFLTeamAnalysis(BaseModel):
    recent_avg: Optional[Union[float, str]] = None
    vs_opponent_avg: Optional[Union[float, str]] = None
    home_avg: Optional[float] = None
    away_avg: Optional[float] = None
    games_in_pool: Optional[int] = None
    team_projected_score: Optional[float] = None
    opponent_projected_score: Optional[float] = None
    winner_name: Optional[str] = None


class NFLTeamProjectionResponse(BaseModel):
    projected_stat: float
    upper_bound: float
    lower_bound: float
    analysis: NFLTeamAnalysis
    likelihood: Optional[Likelihood] = None
    # Game markets (football/game_lines.py). `line_source` says where the
    # headline number came from: "market" (the posted line - the backtest
    # showed the model can't beat it) or "model" (no line posted yet).
    fair_line: Optional[float] = None
    ladder: Optional[ProbabilityLadder] = None
    line_source: Optional[str] = None
    market_line: Optional[float] = None
    model_estimate: Optional[float] = None


# --- Summary Response Models ---

class NFLPlayerProjectionSummary(BaseModel):
    """Summary of all NFL player projections"""
    PASS_ATTEMPTS: Optional[float] = None
    PASS_COMPLETIONS: Optional[float] = None
    PASSING_YARDS: Optional[float] = None
    PASSING_TDS: Optional[float] = None
    INTERCEPTIONS: Optional[float] = None
    RUSHING_ATTEMPTS: Optional[float] = None
    RUSHING_YARDS: Optional[float] = None
    RUSHING_TDS: Optional[float] = None
    RECEPTIONS: Optional[float] = None
    RECEIVING_YARDS: Optional[float] = None
    RECEIVING_TDS: Optional[float] = None
    FUMBLES_LOST: Optional[float] = None
    # These are real markets in NFL_VALID_PLAYER_STATS and the roster screen
    # offers them, but they were missing here - so the summary response dropped
    # them and the UI showed no projection for a prop the user could still pick.
    LONGEST_PASS: Optional[float] = None
    LONGEST_RUSH: Optional[float] = None
    LONGEST_RECEPTION: Optional[float] = None
    TARGETS: Optional[float] = None
    FIELD_GOALS_MADE: Optional[float] = None
    FIELD_GOALS_ATTEMPTED: Optional[float] = None
    EXTRA_POINTS_MADE: Optional[float] = None
    # Derived from completions/attempts rather than stored as a column, but it
    # still needs a field here: this model is an explicit allowlist, so a
    # market missing from it is silently dropped from the response with no
    # error anywhere - which is what happened to LONGEST_PASS above.
    COMPLETION_PCT: Optional[float] = None
    YARDS_PER_CARRY: Optional[float] = None
    # Composite and binary markets. Same allowlist trap as above: absent here
    # means silently dropped from the response with no error anywhere.
    RUSH_REC_YARDS: Optional[float] = None
    PASS_RUSH_YARDS: Optional[float] = None
    KICKING_POINTS: Optional[float] = None
    FANTASY_HALF_PPR: Optional[float] = None
    FANTASY_SCORE: Optional[float] = None
    # For a yes/no market this carries the EXPECTED touchdown count, not a
    # probability - the probability lives in the detail response's likelihood.
    ANYTIME_TD: Optional[float] = None


class NFLTeamProjectionSummary(BaseModel):
    """Summary of all NFL team projections"""
    TEAM_POINTS: Optional[float] = None
    TOTAL_YARDS: Optional[float] = None
    PASSING_YARDS: Optional[float] = None
    RUSHING_YARDS: Optional[float] = None
    # Real markets in NFL_VALID_TEAM_STATS that the team panel offers, but
    # missing here - so the summary dropped them and their tiles sat blank
    # (reported Oct 2026: sacks, points against, yards against).
    POINTS_AGAINST: Optional[float] = None
    YARDS_ALLOWED: Optional[float] = None
    PASSING_YARDS_ALLOWED: Optional[float] = None
    RUSHING_YARDS_ALLOWED: Optional[float] = None
    SACKS: Optional[float] = None
    INTERCEPTIONS_FORCED: Optional[float] = None
    COMBINED_SCORE: Optional[float] = None
    SPREAD: Optional[float] = None
    MONEYLINE: Optional[str] = None


# --- Summaries (like basketball) ---
