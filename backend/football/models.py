# backend/football/models.py
# This file defines the database schema for all NFL-related data.
# This version is expanded to include detailed player and team stats.

from sqlalchemy import (
    UniqueConstraint,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import relationship
from database.base import Base

class NFLTeam(Base):
    __tablename__ = "nfl_teams"
    id = Column(Integer, primary_key=True, index=True)
    team_abbr = Column(String, unique=True, index=True, nullable=False)
    team_name = Column(String)
    team_conf = Column(String)
    team_division = Column(String)
    # Branding (see core/branding.py). Colours are always served; logo URLs
    # only when SHOW_TEAM_LOGOS is on.
    team_color = Column(String)
    team_color2 = Column(String)
    team_logo_wikipedia = Column(String)
    team_logo_espn = Column(String)

class NFLPlayer(Base):
    __tablename__ = "nfl_players"
    id = Column(String, primary_key=True, index=True) # NFL uses string IDs (gsis_id)
    display_name = Column(String, index=True)
    position = Column(String)
    team_abbr = Column(String, ForeignKey("nfl_teams.team_abbr"))
    # From nflverse rosters. Points at NFL.com (sometimes ESPN) photos, so it is
    # only ever SERVED when SHOW_PLAYER_HEADSHOTS is on - see core/branding.py.
    headshot_url = Column(String)
    # Roster currency (football/roster.py): the newest season he was on a
    # roster, and his weekly status in it. Hides retired/cut/IR players from
    # matchup rosters without deleting the rows their old games point at.
    roster_season = Column(Integer)
    roster_status = Column(String)

class NFLGame(Base):
    __tablename__ = "nfl_games"
    id = Column(Integer, primary_key=True, index=True)
    game_id_str = Column(String, unique=True) # The string ID from the source
    season = Column(Integer, index=True)
    week = Column(Integer, index=True)
    game_date = Column(Date)
    home_team_abbr = Column(String, ForeignKey("nfl_teams.team_abbr"))
    away_team_abbr = Column(String, ForeignKey("nfl_teams.team_abbr"))
    home_score = Column(Integer)
    away_score = Column(Integer)
    # Kickoff, local (US Eastern) wall-clock time as nflverse publishes it,
    # e.g. "20:15". A string on purpose: the schedule gives no timezone, and
    # turning it into a timestamp would invent one.
    kickoff_time = Column(String)

    # --- Game environment, from the nflverse schedule ---------------------
    #
    # These describe the game BEFORE it is played, which is what makes them
    # usable as model inputs. Everything else the engine reads is a box score
    # - a record of what already happened - so this is the first input that
    # says anything about the game in front of it.
    #
    # LEAKAGE WARNING. The source file also carries a `total` column, which is
    # the FINAL combined score, not the posted line. Seeding that into
    # `total_line` would let the model see the result it is predicting and
    # produce a backtest that looks extraordinary and means nothing. Only
    # `total_line` and `spread_line` are read; see _environment_columns.
    #
    # spread_line is the HOME team's expected margin in nflverse: POSITIVE
    # when the home team is favoured (it "lines up with" result = home - away).
    # This comment said the opposite until Sept 2026, and the code followed it. Stored exactly as given and converted at
    # the point of use, so there is one place to check the sign.
    spread_line = Column(Float)
    total_line = Column(Float)
    home_moneyline = Column(Integer)
    away_moneyline = Column(Integer)

    # Conditions. `roof` is one of outdoors/dome/closed/open; a dome makes
    # temp and wind meaningless rather than zero, which is why they stay NULL
    # rather than being defaulted.
    roof = Column(String)
    surface = Column(String)
    temp = Column(Float)
    wind = Column(Float)
    location = Column(String)            # nflverse: "Home" or "Neutral" (international games)

    # Forecast for an UPCOMING game (football/weather.py, NWS). nflverse fills
    # `wind` only after kickoff, so live projections read forecast_wind
    # instead; backtests never do. Rain is stored for a future test, not applied.
    forecast_wind = Column(Float)        # mph, sustained, kickoff to +3h
    forecast_precip = Column(Integer)    # % chance, highest hour of the game
    forecast_summary = Column(String)    # "Rain Showers Likely"
    forecast_at = Column(DateTime(timezone=True))

    # Days since each side's previous game. A Thursday game on four days'
    # rest is a different proposition from a Sunday on seven.
    home_rest = Column(Integer)
    away_rest = Column(Integer)

    # Relationships
    player_stats = relationship("NFLPlayerGameStats", back_populates="game")
    team_stats = relationship("NFLTeamGameStats", back_populates="game")


class NFLPlayerGameStats(Base):
    __tablename__ = "nfl_player_game_stats"
    id = Column(Integer, primary_key=True, autoincrement=True)
    player_id = Column(String, ForeignKey("nfl_players.id"), index=True)
    game_id = Column(Integer, ForeignKey("nfl_games.id"), index=True)
    # The team the player was on FOR THIS GAME. Without it, home/away can only
    # be inferred from the player's *current* team, which misattributes every
    # game played before a trade and drops games where neither side matches.
    team_abbr = Column(String, index=True)
    # Offensive snaps for this game, from the nflverse snap_counts release.
    # Distinguishes "played but recorded nothing" from a true DNP - without it
    # the only signal is whether a stat was recorded, which conflates the two.
    offense_snaps = Column(Float, default=0)
    
    # Passing Stats
    pass_attempts = Column(Integer, default=0)
    pass_completions = Column(Integer, default=0)
    passing_yards = Column(Float, default=0)
    passing_tds = Column(Integer, default=0)
    interceptions = Column(Float, default=0)
    longest_pass = Column(Integer, default=0)
    
    # Rushing Stats
    rushing_attempts = Column(Integer, default=0)
    rushing_yards = Column(Float, default=0)
    rushing_tds = Column(Integer, default=0)
    longest_rush = Column(Integer, default=0)
    
    # Receiving Stats
    # Targets are a better volume signal than receptions for a receiver: they
    # measure opportunity rather than opportunity plus the quarterback's
    # accuracy, so they hold up through a bad passing day.
    targets = Column(Integer, default=0)
    receptions = Column(Integer, default=0)
    receiving_yards = Column(Float, default=0)
    receiving_tds = Column(Integer, default=0)
    longest_reception = Column(Integer, default=0)
    
    # Kicking. Kickers were excluded from the seed entirely until now - they
    # take no offensive snaps, so every filter built around snap counts dropped
    # them. Their markets are also the clearest case for position-scoped props:
    # nobody wants FGM on a wide receiver's card.
    field_goals_made = Column(Integer, default=0)
    field_goals_attempted = Column(Integer, default=0)
    extra_points_made = Column(Integer, default=0)
    extra_points_attempted = Column(Integer, default=0)

    # Other
    fumbles_lost = Column(Float, default=0)
    
    # Relationships
    game = relationship("NFLGame", back_populates="player_stats")
    player = relationship("NFLPlayer")

class NFLTeamGameStats(Base):
    __tablename__ = "nfl_team_game_stats"
    id = Column(Integer, primary_key=True, autoincrement=True)
    team_id = Column(Integer, ForeignKey("nfl_teams.id"), index=True)
    game_id = Column(Integer, ForeignKey("nfl_games.id"), index=True)

    # Offensive Stats
    points_for = Column(Integer, default=0)
    total_yards = Column(Integer, default=0)
    passing_yards = Column(Integer, default=0)
    rushing_yards = Column(Integer, default=0)
    
    # Defensive Stats
    points_against = Column(Integer, default=0)
    yards_allowed = Column(Integer, default=0)
    passing_yards_allowed = Column(Integer, default=0)
    rushing_yards_allowed = Column(Integer, default=0)
    sacks = Column(Float, default=0)
    interceptions_forced = Column(Integer, default=0)
    
    # Relationships
    game = relationship("NFLGame", back_populates="team_stats")
    team = relationship("NFLTeam")


class NFLInjury(Base):
    """
    The weekly injury report, from nflverse `import_injuries`.

    WHY THIS IS DIFFERENT FROM EVERY OTHER TABLE HERE

    Every other input the engine reads is a box score - a record of what
    already happened. The schedule's spread and weather were the first
    exception; this is the second, and the more useful one, because it is the
    only source that says a player will NOT be on the field.

    Measured before building (analysis/probe_injuries.py, 2022-2025):

        Questionable, and still played:   0.907 +/- 0.026  (3.56 sigma)
                                          i.e. 9.3% below the player's own
                                          season mean, combining receiving
                                          (n=772) and rushing (n=261)
        Out:                              4,572 rows, ZERO recorded a stat

    The `Out` line is the one that matters most and needed no model at all.
    Without this table the app cannot know a player is ruled out, so it
    projects him normally and will happily recommend a bet on someone who
    will not take the field.

    LEAKAGE

    `date_modified` is NULL on 25.8% of rows and, where present, can post-date
    kickoff - a status updated to reflect what happened in the game ("left
    with a hamstring injury") is an outcome, not a pre-game input. For the
    live app this is moot: a report read before an unplayed game is pre-game
    by definition. For any BACKTEST it is not, so `as_of_safe` below is what
    the backtest must filter on, and it is deliberately conservative.
    """
    __tablename__ = "nfl_injuries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # gsis_id. Not an FK: the feed lists players who never record a stat and
    # so may not exist in nfl_players, and an FK here would also re-expose the
    # TRUNCATE ... CASCADE hazard that once wiped the user's bet history.
    player_id = Column(String, index=True)
    season = Column(Integer, index=True)
    week = Column(Integer, index=True)
    team_abbr = Column(String, index=True)
    position = Column(String)

    # 'Out' | 'Doubtful' | 'Questionable' | None. NULL on 53% of rows, which
    # means "on the report but carrying no game-status designation" - not
    # "healthy", and not the same as having no row at all.
    report_status = Column(String, index=True)
    practice_status = Column(String)
    report_primary_injury = Column(String)
    date_modified = Column(DateTime(timezone=True))

    # Whether this row may be used by a backtest as of the game's kickoff.
    # Computed at seed time, when the game date is in hand, rather than
    # re-derived at every query - see _injury_as_of_safe in the seeder.
    as_of_safe = Column(Boolean, default=True, index=True)



class NFLDepthOverride(Base):
    """
    A hand-set depth rank that beats the usage heuristic - for when a starter
    is visibly wrong (a new starter who hasn't played for the team yet, a
    benching the box scores can't see). Edited with
    database/depth_override.py. main._apply_depth_overrides.
    """
    __tablename__ = "nfl_depth_overrides"
    id = Column(Integer, primary_key=True)
    team_abbr = Column(String, nullable=False, index=True)
    player_id = Column(String, nullable=False, index=True)
    rank = Column(Integer, nullable=False)          # 1 = starter in his position group
    note = Column(String, nullable=True)
    __table_args__ = (UniqueConstraint("team_abbr", "player_id", name="uq_nfl_depth_override"),)
