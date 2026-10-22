"""
The projection archive (item 18): what the model said, written when it said it.

A past week's projection can't be recomputed later and called "what we
projected" - today's data includes that game's own result, and any model change
since would silently rewrite history. So rows here are IMMUTABLE once written:
only `actual` / `dnp` / `settled_at` are ever filled in afterwards.

kind = "live"           written by the scheduled snapshot job before kickoff
       "reconstructed"  rebuilt for a week before the archive existed, with
                        point-in-time inputs (as_of the game date) but the
                        CURRENT model - labelled as such everywhere it's shown
run  = "midweek" | "pregame" | "backfill"
"""
from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, Index, Integer, String

from database.base import Base


class ProjectionSnapshot(Base):
    __tablename__ = "projection_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    league = Column(String, nullable=False, index=True)
    game_id = Column(Integer, nullable=False, index=True)
    season = Column(Integer, index=True)
    week = Column(Integer, index=True)
    game_date = Column(Date)
    kickoff_at = Column(DateTime)           # UTC, naive
    matchup = Column(String)                # "DAL @ PHI"

    player_id = Column(String, nullable=False, index=True)
    player_name = Column(String)
    position = Column(String)
    team_abbr = Column(String)
    opponent_abbr = Column(String)
    is_home = Column(Boolean)
    depth_rank = Column(Integer)

    market = Column(String, nullable=False)  # stat key, e.g. RECEIVING_YARDS
    projected = Column(Float, nullable=False)
    lower = Column(Float)                    # boom/bust range: projected -/+ 1 sd
    upper = Column(Float)
    sd = Column(Float)
    line = Column(Float)
    line_source = Column(String)             # "posted:<book>" | "recent"
    p_over = Column(Float)                   # % at `line`
    p_under = Column(Float)
    consistency = Column(String)             # tier level (core/consistency.py)
    adjustments = Column(JSON)               # breakdown factors, injury tag, defence context
    model_version = Column(String)
    generated_at = Column(DateTime, nullable=False)
    kind = Column(String, nullable=False, default="live")
    run = Column(String)
    # Was this one of that day's Top Picks when the snapshot was taken (the
    # list users actually saw)? Past Weeks leads with these (item 23e).
    top_pick = Column(Boolean, default=False)

    # Filled after the game, by fill_actuals(). Never touches the fields above.
    actual = Column(Float)
    dnp = Column(Boolean, default=False)
    settled_at = Column(DateTime)

    __table_args__ = (
        Index("ix_snap_week", "league", "season", "week"),
        Index("ix_snap_subject", "league", "game_id", "player_id", "market"),
    )
