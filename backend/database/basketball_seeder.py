# backend/database/basketball_seeder.py
# Loads NBA data from the hoopR (sportsdataverse) parquet releases on GitHub.
#
# Why this source:
#   - Free, no API key, no rate limits - they're just static files on GitHub.
#   - Updated throughout the season (2002 through the current season).
#   - Plain HTTP file downloads, so it works from datacenter IPs. This matters:
#     stats.nba.com (which nba_api wraps) blocks most cloud provider IPs, so an
#     nba_api-based seeder would work locally but break on Render.
#   - It mirrors the nflverse pattern the football seeder already uses, so both
#     sports now work the same way.
#
# Data is ESPN-derived box scores. Season labels use the END year, i.e.
# player_box_2026.parquet is the 2025-26 season.

import os
import sys
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Add parent directory for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.base import Base
from basketball.models import Team, Player, Game, PlayerGameStats, TeamGameStats

# Load .env so this module works when run standalone
# (`python database/basketball_seeder.py`), not just when imported after
# db_updater has already called load_dotenv().
load_dotenv()

# --- Configuration ---
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. Add it to backend/.env, or pass it inline: "
        "DATABASE_URL='postgresql://...' python <script>. Refusing to fall "
        "back to a localhost default, which silently targets the wrong database."
    )

# --- Database Connection ---
engine = create_engine(DATABASE_URL)
print(f"Target database: {DATABASE_URL.rsplit(chr(64), 1)[-1]}")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

HOOPR_BASE = "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/main/nba"

# Season labelled by END year: 2026 == the 2025-26 season.
NBA_CURRENT_SEASON = 2026
SEASONS_TO_LOAD = 5

# ESPN uses its own team abbreviations. Normalize to the standard ones that
# main.py's /teams endpoint filters on (CURRENT_TEAMS_ABBREV) - otherwise
# six teams would silently disappear from the frontend dropdown.
ESPN_ABBR_MAP = {
    "GS": "GSW", "NO": "NOP", "NY": "NYK",
    "SA": "SAS", "UTAH": "UTA", "WSH": "WAS",
}


def _parquet_url(kind: str, season: int) -> str:
    return f"{HOOPR_BASE}/{kind}/parquet/{kind}_{season}.parquet"


def _load_seasons(kind: str, seasons):
    """
    Fetch and concatenate one parquet file per season.

    A missing season (404) is skipped rather than fatal - the upcoming season's
    file doesn't exist until the season starts, and hardcoding around that is
    what broke the football seeder previously.
    """
    frames = []
    for season in seasons:
        url = _parquet_url(kind, season)
        try:
            df = pd.read_parquet(url)
            frames.append(df)
            print(f"  Loaded {kind} {season}: {len(df):,} rows")
        except Exception as e:
            print(f"  ⚠️  Skipping {kind} {season} ({type(e).__name__}: {e})")

    if not frames:
        raise RuntimeError(f"No {kind} data could be loaded for seasons {list(seasons)}")

    return pd.concat(frames, ignore_index=True)


def _pick(df, *candidates, required=True, default=None):
    """
    Resolve a column by trying several candidate names.

    hoopR's schema shifts occasionally (e.g. rebounds vs total_rebounds), so
    rather than hardcoding one name and failing cryptically later, try the
    known variants and fail loudly with the actual columns if none match.
    """
    for name in candidates:
        if name in df.columns:
            return df[name]
    if required:
        raise KeyError(
            f"None of {candidates} found. Available columns: {sorted(df.columns.tolist())}"
        )
    return pd.Series([default] * len(df), index=df.index)


def seed_basketball(seasons=None):
    """Load NBA teams, players, games and box scores from hoopR parquet data."""
    print("--- Starting Basketball Data Seed ---")

    if seasons is None:
        seasons = range(NBA_CURRENT_SEASON - SEASONS_TO_LOAD + 1, NBA_CURRENT_SEASON + 1)
    seasons = list(seasons)
    print(f"Seasons: {seasons}")

    Base.metadata.create_all(bind=engine, tables=[
        Team.__table__, Player.__table__, Game.__table__,
        PlayerGameStats.__table__, TeamGameStats.__table__
    ])

    # Clear old data. Uses TRUNCATE ... CASCADE rather than pandas'
    # if_exists='replace': 'replace' issues a bare DROP TABLE, which Postgres
    # refuses while foreign keys point at the table (basketball_games,
    # basketball_player_game_stats and bets all reference basketball_teams).
    # It would also rebuild tables from DataFrame dtypes, discarding the
    # SQLAlchemy schema - primary keys, foreign keys, indexes.
    print("Clearing old basketball data...")
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text(
                "TRUNCATE TABLE basketball_team_game_stats, "
                "basketball_player_game_stats, basketball_games, "
                "basketball_players, basketball_teams CASCADE;"
            ))

    print("Fetching team box scores...")
    team_box = _load_seasons("team_box", seasons)
    print("Fetching player box scores...")
    player_box = _load_seasons("player_box", seasons)

    _seed_teams(team_box)
    _seed_players(player_box)
    _seed_games(team_box)
    _seed_team_stats(team_box)
    _seed_player_stats(player_box)

    print("--- Basketball Data Seed Complete ---\n")


def _seed_teams(team_box):
    teams = pd.DataFrame({
        "id": _pick(team_box, "team_id"),
        "full_name": _pick(team_box, "team_display_name", "team_name"),
        "abbreviation": _pick(team_box, "team_abbreviation", "team_abbrev"),
        "nickname": _pick(team_box, "team_name", "team_short_display_name"),
        "city": _pick(team_box, "team_location", required=False),
        "year_founded": None,
    }).dropna(subset=["id", "abbreviation"])

    teams["id"] = teams["id"].astype(int)
    teams["abbreviation"] = (
        teams["abbreviation"].astype(str).str.strip().str.upper().replace(ESPN_ABBR_MAP)
    )
    # Keep the most recent row per team, then guard against the unique
    # constraint on abbreviation (relocations can leave stale IDs in history).
    teams = teams.drop_duplicates(subset=["id"], keep="last")
    teams = teams.drop_duplicates(subset=["abbreviation"], keep="last")

    teams.to_sql("basketball_teams", con=engine, if_exists="append", index=False)
    print(f"Loaded {len(teams)} NBA teams.")


def _seed_players(player_box):
    players = pd.DataFrame({
        "id": _pick(player_box, "athlete_id"),
        "full_name": _pick(player_box, "athlete_display_name"),
    }).dropna(subset=["id", "full_name"])

    players["id"] = players["id"].astype(int)
    names = players["full_name"].astype(str).str.split(" ", n=1, expand=True)
    players["first_name"] = names[0]
    players["last_name"] = names[1] if names.shape[1] > 1 else ""
    players = players.drop_duplicates(subset=["id"], keep="last")

    players.to_sql("basketball_players", con=engine, if_exists="append", index=False)
    print(f"Loaded {len(players)} NBA players.")


def _seed_games(team_box):
    """
    Build the games table from team box scores.

    team_box has one row per team per game, so pivot the home/away pair into a
    single game row. Deriving games from the same file as the stats guarantees
    every stat row has a matching game (a separate schedule file could include
    games with no box score, breaking the foreign key).
    """
    df = pd.DataFrame({
        "game_id": _pick(team_box, "game_id"),
        "game_date": _pick(team_box, "game_date"),
        "team_id": _pick(team_box, "team_id"),
        "home_away": _pick(team_box, "team_home_away", "home_away"),
        "score": _pick(team_box, "team_score"),
    }).dropna(subset=["game_id", "team_id", "home_away"])

    df["game_id"] = df["game_id"].astype(int)
    df["team_id"] = df["team_id"].astype(int)
    df["game_date"] = pd.to_datetime(df["game_date"], errors="coerce").dt.date
    df["home_away"] = df["home_away"].astype(str).str.lower()
    df = df.dropna(subset=["game_date"])

    home = df[df["home_away"] == "home"].drop_duplicates(subset=["game_id"], keep="last")
    away = df[df["home_away"] == "away"].drop_duplicates(subset=["game_id"], keep="last")

    games = home.merge(away, on="game_id", suffixes=("_home", "_away"))
    games = pd.DataFrame({
        "id": games["game_id"],
        "game_date": games["game_date_home"],
        "home_team_id": games["team_id_home"],
        "away_team_id": games["team_id_away"],
        "home_team_score": pd.to_numeric(games["score_home"], errors="coerce"),
        "away_team_score": pd.to_numeric(games["score_away"], errors="coerce"),
    })

    games.to_sql("basketball_games", con=engine, if_exists="append",
                 index=False, chunksize=5000)
    print(f"Loaded {len(games):,} NBA games.")


def _seed_team_stats(team_box):
    stats = pd.DataFrame({
        "team_id": _pick(team_box, "team_id"),
        "game_id": _pick(team_box, "game_id"),
        "is_home": _pick(team_box, "team_home_away", "home_away").astype(str).str.lower().eq("home"),
        "points": _pick(team_box, "team_score"),
        "opponent_points": _pick(team_box, "opponent_team_score"),
        "assists": _pick(team_box, "assists"),
        "rebounds": _pick(team_box, "total_rebounds", "rebounds"),
        "blocks": _pick(team_box, "blocks"),
        "steals": _pick(team_box, "steals"),
        "field_goals_attempted": _pick(team_box, "field_goals_attempted"),
        "field_goals_made": _pick(team_box, "field_goals_made"),
        "three_pointers_attempted": _pick(team_box, "three_point_field_goals_attempted"),
        "three_pointers_made": _pick(team_box, "three_point_field_goals_made"),
        "free_throws_attempted": _pick(team_box, "free_throws_attempted"),
        "free_throws_made": _pick(team_box, "free_throws_made"),
        "turnovers": _pick(team_box, "total_turnovers", "turnovers"),
    }).dropna(subset=["team_id", "game_id"])

    stats["team_id"] = stats["team_id"].astype(int)
    stats["game_id"] = stats["game_id"].astype(int)
    stats = _coerce_numeric(stats, skip={"team_id", "game_id", "is_home"})
    stats = _restrict_to_known_games(stats)

    stats.to_sql("basketball_team_game_stats", con=engine, if_exists="append",
                 index=False, chunksize=5000)
    print(f"Loaded {len(stats):,} team game stat rows.")


def _seed_player_stats(player_box):
    stats = pd.DataFrame({
        "player_id": _pick(player_box, "athlete_id"),
        "game_id": _pick(player_box, "game_id"),
        "team_id": _pick(player_box, "team_id"),
        "is_home": _pick(player_box, "athlete_home_away", "home_away", "team_home_away").astype(str).str.lower().eq("home"),
        "points": _pick(player_box, "points"),
        "rebounds": _pick(player_box, "rebounds", "total_rebounds"),
        "assists": _pick(player_box, "assists"),
        "steals": _pick(player_box, "steals"),
        "blocks": _pick(player_box, "blocks"),
        "turnovers": _pick(player_box, "turnovers", "total_turnovers"),
        "field_goals_attempted": _pick(player_box, "field_goals_attempted"),
        "field_goals_made": _pick(player_box, "field_goals_made"),
        "three_pointers_attempted": _pick(player_box, "three_point_field_goals_attempted"),
        "three_pointers_made": _pick(player_box, "three_point_field_goals_made"),
        "free_throws_attempted": _pick(player_box, "free_throws_attempted"),
        "free_throws_made": _pick(player_box, "free_throws_made"),
        "minutes_played": _pick(player_box, "minutes"),
    }).dropna(subset=["player_id", "game_id", "team_id"])

    for col in ("player_id", "game_id", "team_id"):
        stats[col] = stats[col].astype(int)
    stats = _coerce_numeric(stats, skip={"player_id", "game_id", "team_id", "is_home"})

    # The projection engine filters on minutes played; DNPs carry no signal.
    stats = stats[stats["minutes_played"].fillna(0) > 0]
    stats = _restrict_to_known_games(stats)

    stats.to_sql("basketball_player_game_stats", con=engine, if_exists="append",
                 index=False, chunksize=5000)
    print(f"Loaded {len(stats):,} player game stat rows.")


def _coerce_numeric(df, skip):
    for col in df.columns:
        if col not in skip:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _restrict_to_known_games(stats):
    """
    Drop stat rows whose game or team didn't make it into the parent tables.

    Box score files occasionally reference a game that failed to pivot cleanly
    (e.g. a missing home/away counterpart), which would violate the foreign
    key and abort the whole insert.
    """
    with engine.connect() as connection:
        game_ids = {r[0] for r in connection.execute(text("SELECT id FROM basketball_games"))}
        team_ids = {r[0] for r in connection.execute(text("SELECT id FROM basketball_teams"))}

    before = len(stats)
    stats = stats[stats["game_id"].isin(game_ids) & stats["team_id"].isin(team_ids)]
    dropped = before - len(stats)
    if dropped:
        print(f"  (dropped {dropped:,} rows with no matching game/team)")
    return stats


if __name__ == "__main__":
    seed_basketball()
