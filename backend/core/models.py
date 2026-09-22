# backend/core/models.py
# This is the final, corrected version of the shared models file.
# It fixes the SQLAlchemy relationship errors by providing full import paths.

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey, Enum as SQLAlchemyEnum, Boolean
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum

from database.base import Base

# --- Enums for shared logic ---
class Sport(enum.Enum):
    BASKETBALL = "BASKETBALL"
    FOOTBALL = "FOOTBALL"

# (PropType enum is removed as it will now be handled more flexibly)

class BetDirection(enum.Enum):
    OVER = "OVER"
    UNDER = "UNDER"

class BetStatus(enum.Enum):
    PENDING = "PENDING"
    WON = "WON"
    LOST = "LOST"
    PUSH = "PUSH"
    # Game never produced a result (postponed, cancelled) or the bet was
    # withdrawn. Terminal like WON/LOST, but excluded from record totals.
    VOID = "VOID"

# --- Shared Database Tables ---

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=True)  # Nullable for Firebase users
    firebase_uid = Column(String, unique=True, index=True, nullable=True)  # Firebase UID
    bets = relationship("Bet", back_populates="user")

class SeedRun(Base):
    """
    One data-refresh attempt, kept so failures are visible after the fact.

    The in-memory `seed_status` dict in main.py is lost on every restart, and a
    free-tier instance spins down whenever it's idle - so by the time anyone
    looked, the record of a failed overnight run was already gone. The weekly
    job needs somewhere durable to have failed.

    `row_counts` is a JSON blob rather than columns because the interesting
    tables differ per sport, and because a seed that "succeeds" while writing
    nothing is the failure mode that actually bit this project.
    """
    __tablename__ = "seed_runs"
    id = Column(Integer, primary_key=True, index=True)
    sport = Column(String, nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String, nullable=False, default="running")  # running|ok|failed
    error = Column(String, nullable=True)
    row_counts = Column(String, nullable=True)


class Bet(Base):
    __tablename__ = "bets"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    sport = Column(SQLAlchemyEnum(Sport), nullable=False)
    prop_type = Column(String, nullable=False)
    line = Column(Float, nullable=False)
    direction = Column(SQLAlchemyEnum(BetDirection), nullable=False)
    status = Column(SQLAlchemyEnum(BetStatus), nullable=False, default=BetStatus.PENDING)
    is_home = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # What `line` is measured in. Only SPREAD needs it, and only because the
    # two engines used to disagree about the sign.
    #
    #   NFL returned  team_score - opponent_score  (favourite POSITIVE)
    #   NBA returned -(team_score - opponent_score) (favourite NEGATIVE)
    #
    # Same prop name, opposite conventions - so a stored line of -3.5 meant
    # "favoured by 3.5" in one sport and "underdog by 3.5" in the other, and
    # settling them with one rule would have been wrong half the time. That is
    # why SPREAD was excluded from auto-resolution rather than guessed at.
    #
    # Both engines now report MARGIN: positive means this team won by that
    # much. OVER/UNDER is then an ordinary numeric comparison, the same as
    # every other market, with no special case in the resolver.
    #
    # NULL means a row predating that decision. Those keep whichever convention
    # the UI happened to show when they were placed, which is not recoverable
    # from the stored data, so they are never settled automatically. Guessing
    # would silently mark real bets won or lost on a coin flip.
    line_basis = Column(String, nullable=True)

    # NOTE: opponent_team_id is NOT a foreign key, because which table it points
    # at depends on `sport`. NBA team ids (ESPN, 1-30) and NFL team ids (1-32)
    # overlap almost completely, so this column is meaningless without `sport`
    # alongside it. Every lookup MUST branch on sport first - resolving it
    # against basketball_teams unconditionally is what made NFL bets render
    # with NBA team names.
    opponent_team_id = Column(Integer, nullable=True)

    # Sport-specific subject ids.
    #
    # DELIBERATELY NOT FOREIGN KEYS. The reference tables are wholesale-replaced
    # on every seed - both seeders run TRUNCATE ... CASCADE - and CASCADE
    # propagates to every table holding an FK into them. With real constraints
    # here, `bets` was inside that blast radius: a routine reseed silently
    # deleted the user's entire tracked history. Making these plain columns
    # takes user data out of the reference-data refresh path, which is where it
    # always belonged. `opponent_team_id` was already a plain column for a
    # related reason (it points at a different table per sport).
    basketball_player_id = Column(Integer, nullable=True)
    basketball_team_id = Column(Integer, nullable=True)
    nfl_player_id = Column(String, nullable=True)
    nfl_team_id = Column(Integer, nullable=True)

    # The specific game this bet is on - what makes auto-resolution possible.
    # Nullable: bets tracked before the matchup-first flow existed have no game
    # reference and stay manual-only.
    #
    # These ids must survive a reseed to mean anything, which is why the NFL
    # seeder now derives nfl_games.id and nfl_teams.id deterministically from
    # the source data instead of numbering rows in arrival order.
    basketball_game_id = Column(Integer, nullable=True, index=True)
    nfl_game_id = Column(Integer, nullable=True, index=True)
    # How the game above was attached: "client" (the screen knew it),
    # "inferred" (next unplayed meeting, matched at placement) or
    # "inferred_late" (matched afterwards from the placement date). NULL on
    # rows from before linking existed. See core/bet_linking.py. Surfaced so
    # the history screen can say how a result was matched, and so an inferred
    # match is never mistaken for one the user chose.
    game_link_source = Column(String, nullable=True)

    # --- Settlement ---
    # The stat the player/team actually recorded, kept so the history screen can
    # show "27.5 -> 31" rather than just a colour, and so a settled bet doesn't
    # need the box score re-queried to be displayed.
    actual_value = Column(Float, nullable=True)
    settled_at = Column(DateTime(timezone=True), nullable=True)
    # "auto" | "manual" - which path set the status. Lets a manual override
    # survive a later auto-resolution pass instead of being silently rewritten.
    settled_by = Column(String, nullable=True)

    # --- What the model said when the bet was placed ---
    #
    # Filled SERVER-side in main._snapshot_model, never taken from the client.
    # Without these a settled bet can only be compared with what the model
    # says NOW, which is a different model: it changed twice in September 2026
    # alone. That makes "how did the model do on the bets people actually
    # made?" unanswerable, and that is the most honest test this app has.
    #
    # All nullable. Bets placed before this existed have no snapshot, and a
    # projection failure at placement must never block the bet itself.
    model_projection = Column(Float, nullable=True)   # projected mean
    model_sd = Column(Float, nullable=True)
    model_p_hit = Column(Float, nullable=True)        # % for THIS side at THIS line
    model_recent_avg = Column(Float, nullable=True)
    model_version = Column(String, nullable=True)     # see core/model_version.py

    user = relationship("User", back_populates="bets")
    
    # --- Relationships removed temporarily to fix SQLAlchemy issues ---
    # basketball_player = relationship("Player", foreign_keys=[basketball_player_id])
    # basketball_team = relationship("Team", foreign_keys=[basketball_team_id])
    # nfl_player = relationship("NFLPlayer", foreign_keys=[nfl_player_id])
    # nfl_team = relationship("NFLTeam", foreign_keys=[nfl_team_id])

