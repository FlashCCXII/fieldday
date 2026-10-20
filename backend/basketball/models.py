# basketball/models.py
# This version adds an 'is_home' field to the stats tables.

from sqlalchemy import (
    DateTime,
    Column,
    Integer,
    String,
    Float,
    ForeignKey,
    Date,
    Boolean
)
from sqlalchemy.orm import relationship
from database.base import Base

# --- Mapped Database Tables ---

class Team(Base):
    __tablename__ = "basketball_teams"
    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False)
    abbreviation = Column(String, nullable=False, unique=True, index=True)
    nickname = Column(String)
    city = Column(String)
    year_founded = Column(Integer)
    # Branding from hoopR/ESPN team data (see core/branding.py). Colours always
    # served; the logo only when SHOW_TEAM_LOGOS is on.
    color = Column(String)
    alternate_color = Column(String)
    logo_url = Column(String)

class Player(Base):
    __tablename__ = "basketball_players"
    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False, index=True)
    first_name = Column(String)
    last_name = Column(String)
    # CURRENT team and position from ESPN's team rosters (database/nba_rosters.py).
    # The box scores only say where a player HAS played, so a new season's
    # rosters - offseason trades, rookies - are empty until games are played
    # without this. NULL team = on no roster (or rosters never loaded).
    team_id = Column(Integer, nullable=True, index=True)
    position = Column(String, nullable=True)
    roster_updated_at = Column(DateTime(timezone=True), nullable=True)

class Game(Base):
    __tablename__ = "basketball_games"
    id = Column(Integer, primary_key=True)
    game_date = Column(Date, nullable=False, index=True)
    home_team_id = Column(Integer, ForeignKey("basketball_teams.id"))
    away_team_id = Column(Integer, ForeignKey("basketball_teams.id"))
    home_team_score = Column(Integer)
    away_team_score = Column(Integer)
    # Tip-off, UTC. From the schedule file; NULL for games seeded from box
    # scores only. game_date is the US Eastern date (core/clock.py).
    start_time = Column(DateTime(timezone=True))
    # Posted game lines from The Odds API (odds/fetch.py), median across US
    # books. spread_line is the HOME margin (+ = home favoured), the same
    # convention as nfl_games.spread_line.
    spread_line = Column(Float)
    total_line = Column(Float)
    lines_updated_at = Column(DateTime(timezone=True))
    # 1 preseason, 2 regular season, 3 postseason (from the box scores).
    season_type = Column(Integer)

    home_team = relationship("Team", foreign_keys=[home_team_id])
    away_team = relationship("Team", foreign_keys=[away_team_id])
    player_stats = relationship("PlayerGameStats", back_populates="game")
    team_stats = relationship("TeamGameStats", back_populates="game")

class PlayerGameStats(Base):
    __tablename__ = "basketball_player_game_stats"
    id = Column(Integer, primary_key=True, autoincrement=True)
    player_id = Column(Integer, ForeignKey("basketball_players.id"), index=True)
    game_id = Column(Integer, ForeignKey("basketball_games.id"), index=True)
    team_id = Column(Integer, ForeignKey("basketball_teams.id"), index=True)
    is_home = Column(Boolean) # <-- ADDED

    points = Column(Integer)
    rebounds = Column(Integer)
    assists = Column(Integer)
    steals = Column(Integer)
    blocks = Column(Integer)
    turnovers = Column(Integer)
    field_goals_attempted = Column(Integer)
    field_goals_made = Column(Integer)
    three_pointers_attempted = Column(Integer)
    three_pointers_made = Column(Integer)
    free_throws_attempted = Column(Integer)
    free_throws_made = Column(Integer)
    minutes_played = Column(Float)

    game = relationship("Game", back_populates="player_stats")
    player = relationship("Player")
    team = relationship("Team")

class TeamGameStats(Base):
    __tablename__ = 'basketball_team_game_stats'
    id = Column(Integer, primary_key=True, autoincrement=True)
    team_id = Column(Integer, ForeignKey('basketball_teams.id'))
    game_id = Column(Integer, ForeignKey('basketball_games.id'))
    is_home = Column(Boolean) # <-- ADDED
    
    points = Column(Integer)
    opponent_points = Column(Integer)
    assists = Column(Integer)
    rebounds = Column(Integer)
    blocks = Column(Integer)
    steals = Column(Integer)
    field_goals_attempted = Column(Integer)
    field_goals_made = Column(Integer)
    three_pointers_attempted = Column(Integer)
    three_pointers_made = Column(Integer)
    free_throws_attempted = Column(Integer)
    free_throws_made = Column(Integer)
    turnovers = Column(Integer)

    game = relationship("Game", back_populates="team_stats")
    team = relationship("Team")
