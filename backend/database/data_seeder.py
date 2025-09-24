# backend/database/data_seeder.py
# This is the final, definitive version of the data seeder.
# It fixes the KeyError by correctly handling inconsistent column names from the data source.

import os
import sys
import pandas as pd
# import nfl_data_py as nfl
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from datetime import datetime

# Add the parent directory ('backend') to path to allow imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.base import Base
from football.models import NFLTeam, NFLPlayer, NFLGame, NFLPlayerGameStats, NFLTeamGameStats

# --- Configuration ---
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://user:password@localhost:5432/field_day_db")

# --- Database Connection ---
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# --- Data Normalization Mapping ---
TEAM_ABBR_MAP = {
    "ARZ": "ARI", "HST": "HOU", "CLV": "CLE", "BLT": "BAL",
    "OAK": "LV", "SD": "LAC", "STL": "LAR", "SL": "LAR", "LA": "LAR",
}

# --- Seeding Logic ---

def create_and_clean_tables():
    """Ensures tables exist and truncates them for a clean seed."""
    print("Ensuring NFL tables exist and clearing old data...")
    Base.metadata.create_all(bind=engine, tables=[
        NFLTeam.__table__, NFLPlayer.__table__, NFLGame.__table__, 
        NFLPlayerGameStats.__table__, NFLTeamGameStats.__table__
    ])
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text("TRUNCATE TABLE nfl_team_game_stats, nfl_player_game_stats, nfl_games, nfl_players, nfl_teams RESTART IDENTITY CASCADE;"))
    print("NFL tables are clean and ready.")

def load_teams_and_players(years_to_fetch):
    """Loads foundational team and player data for the specified years."""
    print("Loading NFL teams...")
    teams_df = nfl.import_team_desc()
    current_teams = ['ARI', 'ATL', 'BAL', 'BUF', 'CAR', 'CHI', 'CIN', 'CLE', 'DAL', 'DEN', 'DET', 'GB', 'HOU', 'IND', 'JAX', 'KC', 'LV', 'LAC', 'LAR', 'MIA', 'MIN', 'NE', 'NO', 'NYG', 'NYJ', 'PHI', 'PIT', 'SF', 'SEA', 'TB', 'TEN', 'WAS']
    teams_df = teams_df[teams_df['team_abbr'].isin(current_teams)]
    teams_df = teams_df[['team_abbr', 'team_name', 'team_conf', 'team_division']]
    teams_df['id'] = range(1, len(teams_df) + 1)
    teams_df.to_sql('nfl_teams', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(teams_df)} NFL teams.")

    print("Loading all players from the last 10+ seasons...")
    rosters_df = nfl.import_seasonal_rosters(years_to_fetch)
    players_df = rosters_df[['player_id', 'player_name', 'position', 'team']].drop_duplicates(subset=['player_id'])
    players_df.rename(columns={'player_id': 'id', 'player_name': 'display_name', 'team': 'team_abbr'}, inplace=True)
    players_df['team_abbr'] = players_df['team_abbr'].replace(TEAM_ABBR_MAP)
    players_df.to_sql('nfl_players', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(players_df)} players.")
    return teams_df

def process_and_load_data(weekly_df, schedules_df, pbp_df, teams_df, is_update=False):
    """Helper function to process and load all game, player, and team stat dataframes."""
    if weekly_df.empty or schedules_df.empty:
        print("Skipping data processing due to empty dataframes.")
        return

    print("Loading games...")
    games_df = schedules_df[['game_id', 'season', 'week', 'gameday', 'home_team', 'away_team', 'home_score', 'away_score']].drop_duplicates(subset=['game_id'])
    games_df.rename(columns={'game_id': 'game_id_str', 'gameday': 'game_date', 'home_team': 'home_team_abbr', 'away_team': 'away_team_abbr'}, inplace=True)
    games_df['home_team_abbr'] = games_df['home_team_abbr'].replace(TEAM_ABBR_MAP)
    games_df['away_team_abbr'] = games_df['away_team_abbr'].replace(TEAM_ABBR_MAP)
    
    with engine.connect() as conn:
        max_id = conn.execute(text("SELECT MAX(id) FROM nfl_games")).scalar() or 0
        games_df['id'] = range(max_id + 1, len(games_df) + max_id + 1)

    game_id_map = pd.Series(games_df.id.values, index=games_df.game_id_str).to_dict()
    games_to_load = games_df[['id', 'game_id_str', 'season', 'week', 'game_date', 'home_team_abbr', 'away_team_abbr', 'home_score', 'away_score']]
    games_to_load.to_sql('nfl_games', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(games_to_load)} games.")

    print("Loading player stats...")
    stats_df = weekly_df.copy()
    
    game_lookup = games_df.melt(
        id_vars=['id', 'season', 'week'],
        value_vars=['home_team_abbr', 'away_team_abbr'],
        var_name='_home_away',
        value_name='team_abbr'
    )[['season', 'week', 'team_abbr', 'id']].rename(columns={'id': 'game_id'})

    # --- FIX: Handle inconsistent column names for the player's team ---
    if 'recent_team' in stats_df.columns:
        team_col = 'recent_team'
    elif 'team' in stats_df.columns:
        team_col = 'team'
    else:
        raise KeyError("Could not find a team column ('recent_team' or 'team') in the weekly stats data.")

    stats_df[team_col] = stats_df[team_col].replace(TEAM_ABBR_MAP)
    stats_with_game_id = pd.merge(
        stats_df, game_lookup,
        how='left',
        left_on=['season', 'week', team_col],
        right_on=['season', 'week', 'team_abbr']
    )
    
    stats_with_game_id.dropna(subset=['game_id', 'player_id'], inplace=True)
    stats_with_game_id['game_id'] = stats_with_game_id['game_id'].astype(int)

    stats_columns_map = {
        'player_id': 'player_id', 'game_id': 'game_id',
        'attempts': 'pass_attempts', 'completions': 'pass_completions',
        'passing_yards': 'passing_yards', 'passing_tds': 'passing_tds',
        'interceptions': 'interceptions', 'passing_air_yards': 'longest_pass',
        'carries': 'rushing_attempts', 'rushing_yards': 'rushing_yards',
        'rushing_tds': 'rushing_tds', 'rushing_fumbles_lost': 'fumbles_lost',
        'receptions': 'receptions', 'receiving_yards': 'receiving_yards',
        'receiving_tds': 'receiving_tds', 'receiving_air_yards': 'longest_reception'
    }
    cols_to_use = {k: v for k, v in stats_columns_map.items() if k in stats_with_game_id.columns}
    stats_to_load = stats_with_game_id[list(cols_to_use.keys())].rename(columns=cols_to_use)
    
    for col in stats_to_load.columns:
        if col not in ['player_id', 'game_id']:
             stats_to_load[col] = pd.to_numeric(stats_to_load[col], errors='coerce').fillna(0)

    stats_to_load.to_sql('nfl_player_game_stats', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(stats_to_load)} NFL player stat lines.")
    
    print("Aggregating and loading NFL team stats...")
    if not pbp_df.empty:
        pbp_df.dropna(subset=['posteam'], inplace=True)
        team_stats = pbp_df.groupby(['game_id', 'posteam']).agg(
            total_yards=('yards_gained', 'sum'),
            passing_yards=('passing_yards', 'sum'),
            rushing_yards=('rushing_yards', 'sum'),
            sacks=('sack', 'sum'),
            interceptions_forced=('interception', 'sum')
        ).reset_index()
        team_stats.rename(columns={'posteam': 'team_abbr', 'game_id': 'game_id_str'}, inplace=True)
        team_stats['game_id'] = team_stats['game_id_str'].map(game_id_map)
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

def seed_football():
    """Performs the entire football data seeding process."""
    create_and_clean_tables()
    
    current_year = datetime.now().year
    historical_years = list(range(current_year - 11, current_year))
    
    teams_df = load_teams_and_players(historical_years + [current_year])
    
    print(f"Fetching historical NFL data for seasons: {historical_years}...")
    
    historical_weekly = nfl.import_weekly_data(historical_years)
    historical_schedules = nfl.import_schedules(historical_years)
    historical_pbp = nfl.import_pbp_data(historical_years)
    process_and_load_data(historical_weekly, historical_schedules, historical_pbp, teams_df)

    # --- Fetch and Load Current Season Data ---
    print(f"\nFetching live data for the current {current_year} season...")
    try:
        current_pbp_url = f"https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{current_year}.parquet"
        current_weekly_url = f"https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{current_year}.parquet"
        current_games_url = f"https://github.com/nflverse/nfldata/raw/master/data/games.csv" # Use the reliable games.csv for schedules

        current_pbp = pd.read_parquet(current_pbp_url)
        current_weekly = pd.read_parquet(current_weekly_url)
        current_schedules = pd.read_csv(current_games_url)
        current_schedules = current_schedules[current_schedules['season'] == current_year]
        
        if current_weekly.empty:
            print("No data available yet for the current season.")
        else:
            print("Processing and loading current season data...")
            process_and_load_data(current_weekly, current_schedules, current_pbp, teams_df, is_update=True)

    except Exception as e:
        print(f"Could not fetch live data for {current_year}. The season may not have started or the data source may not be updated yet. Error: {e}")

    print("\n--- Football Data Seed Finished ---\n")

if __name__ == "__main__":
    seed_football()


        