# backend/database/fetch_nfl_updates.py
# This script fetches historical + ongoing NFL data, stores it in Postgres, and saves raw CSVs to S3.

import os
import sys
import pandas as pd
import boto3
import nfl_data_py as nfl
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from datetime import datetime

# Add parent directory for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.base import Base
from football.models import NFLTeam, NFLPlayer, NFLGame, NFLPlayerGameStats, NFLTeamGameStats
from dotenv import load_dotenv

# --- Configuration ---
# Same trap as data_seeder.py had: without load_dotenv() this script silently
# falls back to localhost:5432 and updates a different database than the app.
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. Add it to backend/.env, or pass it inline: "
        "DATABASE_URL='postgresql://...' python <script>. Refusing to fall "
        "back to a localhost default, which silently targets the wrong database."
    )
DATA_DIR = "/tmp/field_day_data"
os.makedirs(DATA_DIR, exist_ok=True)

# AWS S3
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME", "field-day-hoopdata")
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID", "AKIA3IDMF532PR25ZD2P")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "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")
AWS_REGION = os.getenv("S3_REGION", "us-east-2")

# --- Database Connection ---
engine = create_engine(DATABASE_URL)
print(f"Target database: {DATABASE_URL.rsplit(chr(64), 1)[-1]}")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# --- AWS S3 Client ---
s3_client = boto3.client(
    "s3",
    region_name=AWS_REGION,
    aws_access_key_id=AWS_ACCESS_KEY_ID,
    aws_secret_access_key=AWS_SECRET_ACCESS_KEY
)

# --- Helper functions ---
def upload_to_s3(file_path: str, s3_key: str):
    print(f"Uploading {file_path} -> s3://{S3_BUCKET_NAME}/{s3_key}")
    s3_client.upload_file(file_path, S3_BUCKET_NAME, s3_key)

def timestamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")

# --- NFL Data Fetching ---
# nflverse player_stats release: latest confirmed is 2024; 2025+ may 404
LAST_AVAILABLE_SEASON = 2024

def fetch_nfl_data():
    current_year = datetime.now().year
    start_year = max(1999, current_year - 10)
    years_to_fetch = [y for y in range(start_year, current_year + 1) if y <= LAST_AVAILABLE_SEASON]
    print(f"Fetching NFL data for seasons: {years_to_fetch}")

    weekly_df = nfl.import_weekly_data(years_to_fetch, downcast=True)
    pbp_df = nfl.import_pbp_data(years_to_fetch, downcast=True)
    teams_df = nfl.import_team_desc()

    return teams_df, weekly_df, pbp_df

# --- Seeding Functions ---
def seed_football():
    print("--- Starting Football Data Fetch ---")
    db = SessionLocal()
    ts = timestamp()

    teams_df, weekly_df, pbp_df = fetch_nfl_data()

    # --- Create Tables ---
    print("Ensuring NFL tables exist...")
    Base.metadata.create_all(bind=engine, tables=[
        NFLTeam.__table__, NFLPlayer.__table__, NFLGame.__table__,
        NFLPlayerGameStats.__table__, NFLTeamGameStats.__table__
    ])

    # --- Truncate tables ---
    print("Truncating existing NFL data...")
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text(
                "TRUNCATE TABLE nfl_team_game_stats, nfl_player_game_stats, nfl_games, nfl_players, nfl_teams RESTART IDENTITY CASCADE;"
            ))
    print("Existing data cleared.")

    # --- Teams ---
    teams_df = teams_df[['team_abbr', 'team_name', 'team_conf', 'team_division', 'team_color', 'team_logo_wikipedia']]
    teams_df['id'] = range(1, len(teams_df) + 1)
    teams_df.to_sql('nfl_teams', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(teams_df)} NFL teams.")
    teams_csv = os.path.join(DATA_DIR, f"nfl_teams_{ts}.csv")
    teams_df.to_csv(teams_csv, index=False)
    upload_to_s3(teams_csv, f"nfl/teams/nfl_teams_{ts}.csv")

    # --- Players ---
    players_df = weekly_df[['player_id', 'player_display_name', 'position', 'recent_team']].drop_duplicates(subset=['player_id'])
    players_df.rename(columns={'player_id': 'id', 'player_display_name': 'display_name', 'recent_team': 'team_abbr'}, inplace=True)
    players_df.to_sql('nfl_players', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(players_df)} NFL players.")
    players_csv = os.path.join(DATA_DIR, f"nfl_players_{ts}.csv")
    players_df.to_csv(players_csv, index=False)
    upload_to_s3(players_csv, f"nfl/players/nfl_players_{ts}.csv")

    # --- Games ---
    games_df = weekly_df[['game_id', 'season', 'week', 'gameday', 'home_team', 'away_team', 'home_score', 'away_score']].drop_duplicates(subset=['game_id'])
    games_df.rename(columns={'game_id': 'game_id_str', 'gameday': 'game_date', 'home_team': 'home_team_abbr', 'away_team': 'away_team_abbr'}, inplace=True)
    games_df['id'] = range(1, len(games_df) + 1)
    game_id_map = pd.Series(games_df.id.values, index=games_df.game_id_str).to_dict()
    games_df.to_sql('nfl_games', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(games_df)} NFL games.")
    games_csv = os.path.join(DATA_DIR, f"nfl_games_{ts}.csv")
    games_df.to_csv(games_csv, index=False)
    upload_to_s3(games_csv, f"nfl/games/nfl_games_{ts}.csv")

    # --- Player Stats ---
    stats_df = weekly_df.copy()
    stats_df['game_id'] = stats_df['game_id'].map(game_id_map)
    stats_df.dropna(subset=['game_id', 'player_id'], inplace=True)
    stats_df['game_id'] = stats_df['game_id'].astype(int)

    stats_columns = {
        'player_id': 'player_id', 'game_id': 'game_id',
        'attempts': 'pass_attempts', 'completions': 'pass_completions',
        'passing_yards': 'passing_yards', 'passing_tds': 'passing_tds',
        'interceptions': 'interceptions', 'passing_air_yards': 'longest_pass',
        'carries': 'rushing_attempts', 'rushing_yards': 'rushing_yards',
        'rushing_tds': 'rushing_tds', 'rushing_fumbles_lost': 'fumbles_lost',
        'receptions': 'receptions', 'receiving_yards': 'receiving_yards',
        'receiving_tds': 'receiving_tds', 'receiving_air_yards': 'longest_reception'
    }

    existing_cols = {k: v for k, v in stats_columns.items() if k in stats_df.columns}
    stats_df = stats_df[list(existing_cols.keys())].rename(columns=existing_cols)

    for col in stats_df.columns:
        if col not in ['player_id', 'game_id']:
            stats_df[col] = pd.to_numeric(stats_df[col], errors='coerce').fillna(0)

    stats_df.to_sql('nfl_player_game_stats', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(stats_df)} NFL player stat lines.")
    stats_csv = os.path.join(DATA_DIR, f"nfl_player_game_stats_{ts}.csv")
    stats_df.to_csv(stats_csv, index=False)
    upload_to_s3(stats_csv, f"nfl/player_game_stats/nfl_player_game_stats_{ts}.csv")

    # --- Team Stats ---
    team_stats = pbp_df.groupby(['game_id', 'posteam']).agg(
        total_yards=('yards_gained', 'sum'),
        passing_yards=('passing_yards', 'sum'),
        rushing_yards=('rushing_yards', 'sum'),
        sacks=('sack', 'sum'),
        interceptions_forced=('interception', 'sum')
    ).reset_index()
    team_stats.rename(columns={'posteam': 'team_abbr'}, inplace=True)
    team_stats['game_id'] = team_stats['game_id'].map(game_id_map)
    team_stats.dropna(subset=['game_id'], inplace=True)
    team_stats['game_id'] = team_stats['game_id'].astype(int)

    game_scores = games_df[['id', 'home_team_abbr', 'away_team_abbr', 'home_score', 'away_score']]
    team_stats = pd.merge(team_stats, game_scores, left_on='game_id', right_on='id')

    team_stats['points_for'] = team_stats.apply(lambda row: row['home_score'] if row['team_abbr'] == row['home_team_abbr'] else row['away_score'], axis=1)
    team_stats['points_against'] = team_stats.apply(lambda row: row['away_score'] if row['team_abbr'] == row['home_team_abbr'] else row['home_score'], axis=1)

    team_id_map = pd.Series(teams_df.id.values, index=teams_df.team_abbr).to_dict()
    team_stats['team_id'] = team_stats['team_abbr'].map(team_id_map)

    final_team_stats = team_stats[['team_id', 'game_id', 'points_for', 'points_against', 'total_yards', 'passing_yards', 'rushing_yards', 'sacks', 'interceptions_forced']]
    final_team_stats.to_sql('nfl_team_game_stats', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(final_team_stats)} NFL team stat lines.")
    team_stats_csv = os.path.join(DATA_DIR, f"nfl_team_game_stats_{ts}.csv")
    final_team_stats.to_csv(team_stats_csv, index=False)
    upload_to_s3(team_stats_csv, f"nfl/team_game_stats/nfl_team_game_stats_{ts}.csv")

    db.close()
    print("--- NFL Data Fetch Complete ---\n")

# --- Main ---
if __name__ == "__main__":
    seed_football()
