"""
Posted prop lines - the LATEST line per (game, player, market, book).

Not a price history: each fetch overwrites. What the line was when a user
tracked a bet is kept on the bet itself (Bet.market_line / market_book), which
is the history that matters and costs nothing extra to collect.
"""
from sqlalchemy import Column, DateTime, Float, Integer, String, UniqueConstraint

from database.base import Base


class PropLine(Base):
    __tablename__ = "prop_lines"
    __table_args__ = (UniqueConstraint("league", "game_ref", "subject_ref", "market", "book",
                                       name="uq_prop_lines"),)
    id = Column(Integer, primary_key=True)
    league = Column(String, nullable=False, index=True)
    game_ref = Column(String, nullable=False)          # our game id, as a string
    subject_ref = Column(String, nullable=False, index=True)   # our player id
    market = Column(String, nullable=False)            # OUR market key, e.g. RECEIVING_YARDS / pts
    book = Column(String, nullable=False)              # Odds API bookmaker key, e.g. prizepicks
    line = Column(Float, nullable=False)
    over_price = Column(Integer, nullable=True)        # American odds; DFS are indicative
    under_price = Column(Integer, nullable=True)
    fetched_at = Column(DateTime(timezone=True), nullable=False)
    source_player = Column(String, nullable=True)      # name as the book wrote it
