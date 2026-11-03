"""
player_availability: one row per status CHANGE, never updated or deleted.

Item 27a asks for every version of the report, not only the latest: injury
reports as they looked at the time are the hard thing to recover later, and
they are what a fair backtest of the uncertainty rules needs (a status known
BEFORE the game, not after). So ingest only ever INSERTS:

    a player appears or his status/detail changes   -> new row
    a player drops off the report                    -> new row, status AVAILABLE,
                                                        cleared=True
    nothing changed                                  -> nothing written

The current status of a player is simply his newest row.
"""
from sqlalchemy import Boolean, Column, Date, DateTime, Index, Integer, String
from sqlalchemy.sql import func

from database.base import Base


class PlayerAvailability(Base):
    __tablename__ = "player_availability"
    __table_args__ = (Index("ix_avail_league_ref_id", "league", "player_ref", "id"),
                      Index("ix_avail_league_src_id", "league", "source_id", "id"))

    id = Column(Integer, primary_key=True, autoincrement=True)
    league = Column(String, nullable=False, index=True)
    player_ref = Column(String, nullable=True, index=True)   # our id (str); NULL = couldn't match
    source = Column(String, nullable=False, default="espn")
    source_id = Column(String, nullable=False)                # the source's athlete id
    player_name = Column(String)
    team = Column(String)                                     # team at the time of the report
    status = Column(String, nullable=False)                   # OUT | DOUBTFUL | QUESTIONABLE | DAY_TO_DAY | PROBABLE | AVAILABLE
    label = Column(String)                                    # the source's own word ("Day-To-Day", "15-Day-IL")
    reason = Column(String)                                   # injury | rest | illness | suspension | personal | other
    detail = Column(String)                                   # body part / note ("Ankle")
    comment = Column(String)                                  # the source's short note, trimmed
    return_date = Column(Date)
    reported_at = Column(DateTime(timezone=True))             # the source's timestamp for this status
    fetched_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    cleared = Column(Boolean, nullable=False, default=False)
