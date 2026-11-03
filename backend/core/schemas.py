# backend/core/schemas.py
# This file now contains only the shared data models for the application.

from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Union

from .models import BetDirection, BetStatus, Sport

# --- User and Authentication Models ---
# Note: User authentication is now handled by Firebase

# --- Generic Bet Tracking Models ---

class BetCreate(BaseModel):
    sport: Sport
    prop_type: str = Field(..., min_length=1, max_length=40)
    line: float = Field(..., ge=-10000, le=100000)
    direction: BetDirection
    is_home: bool
    opponent_team_id: int

    # Sport-specific IDs are optional
    basketball_player_id: Optional[int] = Field(None)
    basketball_team_id: Optional[int] = Field(None)
    nfl_player_id: Optional[str] = Field(None, max_length=40)
    nfl_team_id: Optional[int] = Field(None)

    # The game this bet is on. Optional so the older single-prop flow keeps
    # working, but without it the bet can only ever be settled by hand.
    basketball_game_id: Optional[int] = Field(None)
    nfl_game_id: Optional[int] = Field(None)

    # The league (core/leagues.py). Optional for NFL/NBA, where it's derived
    # from `sport`; required for any league added after them, whose bets
    # carry only the generic refs below.
    # Lengths capped (Oct 2026 security pass): every client string has a
    # ceiling, so nobody can store megabytes in a pick.
    league: Optional[str] = Field(None, max_length=20)
    game_ref: Optional[str] = Field(None, max_length=80)
    subject_kind: Optional[str] = Field(None, max_length=20)
    subject_ref: Optional[str] = Field(None, max_length=80)
    # Where the user placed it (PrizePicks, DraftKings, ...). Their label,
    # shown in history; nothing settles or prices off it.
    placed_book: Optional[str] = Field(None, max_length=40)

    model_config = ConfigDict(populate_by_name=True)


class BetBatchCreate(BaseModel):
    """
    Several props from one matchup, submitted together.

    The roster screen lets the user tick off multiple players and markets in a
    single pass, so the API accepts them in one request rather than making the
    client fire N sequential POSTs and deal with partial failure itself.
    """
    bets: List[BetCreate] = Field(..., min_length=1, max_length=50)


class BetStatusUpdate(BaseModel):
    """Manual override for cases auto-resolution can't or shouldn't handle."""
    status: BetStatus
    actual_value: Optional[float] = None


class TeamBrand(BaseModel):
    """
    How to draw a team. Built only by core/branding.py.

    `color`/`color2` are always present when the data has them: the app draws
    its own badge from them. `logo_url` is None unless SHOW_TEAM_LOGOS is on,
    so the client never has to know the policy - it shows the logo when given
    one and the badge when not.
    """
    abbr: Optional[str] = None
    color: Optional[str] = None
    color2: Optional[str] = None
    logo_url: Optional[str] = None


class BetOut(BaseModel):
    id: int
    user_id: int
    sport: Sport
    league: Optional[str] = None
    # Pending picks only: the player's injury status now ("Out", "Questionable").
    player_status: Optional[str] = None
    prop_type: str
    line: float
    direction: BetDirection
    status: BetStatus
    is_home: Optional[bool] = None
    created_at: Optional[datetime] = None

    player_name: Optional[str] = None
    team_name: Optional[str] = None
    opponent_name: Optional[str] = None

    # Settlement detail, so the history screen can show the result rather than
    # just a status chip.
    actual_value: Optional[float] = None
    settled_at: Optional[datetime] = None
    settled_by: Optional[str] = None
    game_date: Optional[date] = None
    # True when the bet has a game attached and that market can be settled
    # automatically - drives whether the UI offers "check result" or only a
    # manual override.
    auto_resolvable: bool = False

    # What the model said at placement, so history can show "model had this at
    # 61%" next to the result. Null for bets placed before snapshots existed.
    model_projection: Optional[float] = None
    model_p_hit: Optional[float] = None
    model_version: Optional[str] = None
    # "client" | "inferred" | "inferred_late" | None. See core/bet_linking.py.
    game_link_source: Optional[str] = None
    # Shared by every leg placed together in one slip; None for singles.
    slip_id: Optional[str] = None
    # Enough to rebuild the selection (copy a lineup): the generic refs.
    game_ref: Optional[str] = None
    subject_kind: Optional[str] = None
    subject_ref: Optional[str] = None
    opponent_team_id: Optional[int] = None
    # The posted line for this market when the bet was tracked (odds/).
    market_line: Optional[float] = None
    market_book: Optional[str] = None
    placed_book: Optional[str] = None
    # Imagery for the subject (core/branding.py).
    headshot_url: Optional[str] = None
    team_brand: Optional[TeamBrand] = None

    model_config = ConfigDict(from_attributes=True)


class SlipOut(BaseModel):
    """Bets placed together, with the slip-level result (core/slips.py)."""
    slip_id: Optional[str] = None          # None: a single bet
    created_at: Optional[datetime] = None
    result: str                            # WON | LOST | PUSH | VOID | PENDING
    legs: int
    won: int
    lost: int
    push: int
    void: int
    pending: int
    legs_counted: int                      # legs graded on (pushes/voids drop out)
    bets: List[BetOut]


class BetResolveResult(BaseModel):
    checked: int
    settled: int
    bets: List[BetOut]


# --- Schedule / matchup models ---

class MatchupOut(BaseModel):
    """One scheduled or completed game, league-agnostic."""
    game_id: int
    league: str
    game_date: Optional[date] = None
    season: Optional[int] = None
    week: Optional[int] = None

    home_team_id: Optional[int] = None
    home_team_name: Optional[str] = None
    home_team_abbr: Optional[str] = None
    home_score: Optional[int] = None

    away_team_id: Optional[int] = None
    away_team_name: Optional[str] = None
    away_team_abbr: Optional[str] = None
    away_score: Optional[int] = None

    is_final: bool = False
    # Season records, regular season so far ("3-1", "3-1-1"). core/records.py.
    home_record: Optional[str] = None
    away_record: Optional[str] = None

    home_brand: Optional[TeamBrand] = None
    away_brand: Optional[TeamBrand] = None
    # NFL only. Kickoff as the schedule gives it ("20:15", US Eastern), and the
    # posted spread (the HOME team's expected margin: positive = home
    # favoured, per nflverse) and total.
    kickoff_time: Optional[str] = None
    # Kickoff/tip-off as a UTC instant ("2026-09-28T00:20:00Z"), every league
    # where the source gives a time. The client shows it in the VIEWER's
    # timezone; kickoff_time above is Eastern wall-clock (core/clock.py).
    start_at: Optional[str] = None
    spread_line: Optional[float] = None
    total_line: Optional[float] = None


class RosterPlayer(BaseModel):
    # NBA player ids are integers, NFL ids are gsis strings. A smart union keeps
    # each in its native type so the client can hand the value straight back to
    # /bets without having to know which league it came from.
    id: Union[int, str]
    name: str
    position: Optional[str] = None
    team_id: Optional[int] = None
    team_abbr: Optional[str] = None
    is_home: bool
    # Imagery (core/branding.py): the headshot only when SHOW_PLAYER_HEADSHOTS
    # is on; the team colour always, for the initials avatar's ring.
    headshot_url: Optional[str] = None
    team_color: Optional[str] = None

    # --- Depth, measured rather than declared ---
    # Recent workload: offensive snaps per game (NFL) or minutes (NBA). None
    # when the player has no games in the window - a rookie yet to debut, or
    # anyone the snap-count crosswalk missed.
    usage: Optional[float] = None
    usage_games: int = 0
    # The team those appearances were with. When it differs from team_abbr the
    # player has moved and not yet played for the new side - the UI says so
    # rather than presenting old-team numbers as current ones.
    usage_team: Optional[str] = None
    # Position group, and rank within it by usage. 1 is the starter.
    position_group: Optional[str] = None
    depth_rank: Optional[int] = None
    # This week's injury designation (Out / Doubtful / Questionable), NFL.
    injury_status: Optional[str] = None
    # Whether this player belongs in the default (trimmed) roster view. The
    # rule differs by sport, so the server decides it rather than making every
    # client reimplement it.
    is_primary: bool = False
    # Markets worth offering for THIS player. One flat list for everyone meant
    # a kicker's card showed RECEIVING_YARDS and a quarterback's showed
    # FIELD_GOALS_MADE, each projecting a confident 0.0.
    props: List[str] = Field(default_factory=list)


class MatchupRoster(BaseModel):
    matchup: MatchupOut
    home_players: List[RosterPlayer]
    away_players: List[RosterPlayer]
    player_props: List[str]
    team_props: List[str]

# --- Generic Projection Models ---

class Likelihood(BaseModel):
    percentage: int
    text: str




class BreakdownStep(BaseModel):
    """One step of "how we got here" (core/breakdown.py). `start` and `final`
    carry `value`; `add` and `mult` carry `delta` (and `mult` its factor).
    start.value + sum(delta) == final.value, by construction."""
    key: str
    label: str
    kind: str
    value: Optional[float] = None
    delta: Optional[float] = None
    factor: Optional[float] = None
    note: Optional[str] = None


class RecentGame(BaseModel):
    date: Optional[str] = None
    opponent: Optional[str] = None
    is_home: Optional[bool] = None
    value: float
    # NFL: the player left early and the game was down-weighted (only when the
    # early-exit rule is switched on - football/projection_engine.py).
    cut_short: Optional[bool] = None
    season: Optional[int] = None


class MarketLine(BaseModel):
    """A posted prop line (odds/lookup.py). DFS prices are indicative."""
    book: str
    book_name: str
    line: float
    over_price: Optional[int] = None
    under_price: Optional[int] = None
    fetched_at: str
    game_ref: Optional[str] = None


class Consistency(BaseModel):
    """core/consistency.py. Absent for markets not validated by the backtest."""
    level: str          # high | medium | low
    label: str
    cv: float


class ProbabilityLadder(BaseModel):
    """Displayed hit percentages at every half-point line: over_pct[i] and
    under_pct[i] are for the line start + i*step.
    Built by core.projection_math.probability_ladder, so the client's line
    stepper is a lookup, not a second copy of the probability maths."""
    fair_line: float
    fair_p_over: float
    start: float
    step: float
    over_pct: List[int]
    under_pct: List[int]

class TopPick(BaseModel):
    """
    One ranked suggestion for the Top Picks screen.

    `probability` is the model's own hit rate for this side at `line`.

    `line` is the POSTED line (DFS app / book, odds/) when one has been
    fetched - `line_book` says whose - else the player's recent average
    rounded to a half point, a stand-in for where a book would post.
    """
    league: str
    game_id: int
    game_date: Optional[date] = None
    # NFL only - NBA has no week structure, so the page falls back to the date.
    week: Optional[int] = None
    matchup: str

    player_id: Union[int, str]
    player_name: str
    position: Optional[str] = None
    # Rank within the position group by measured snaps (NFL) or minutes (NBA),
    # so the UI can say "WR2" - which is also the reason the pick passed the
    # "would a book list this?" filter. See core/top_picks.py.
    depth_rank: Optional[int] = None
    team_abbr: Optional[str] = None
    is_home: bool
    opponent_team_id: Optional[int] = None
    headshot_url: Optional[str] = None
    team_color: Optional[str] = None

    prop: str
    line: float
    direction: str
    projected: float
    recent_avg: float
    # How far the projection sits from recent form, in sd units. This is what
    # the list is ranked by, after one-pick-per-player and a per-game cap - the model disagreeing with the naive read is the
    # closest thing to an edge that exists without book prices.
    gap_sds: float
    probability: int
    # Whose posted line `line` is (odds/ book key), or None when it's the
    # player's recent average because nothing is posted.
    line_book: Optional[str] = None
    # Injury status label when he's on a report ("Questionable"), else None.
    # Featured lists only ever carry None/Probable (item 27d); the "waiting"
    # list carries the uncertain ones.
    status: Optional[str] = None
