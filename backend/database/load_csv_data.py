# database/load_csv_data.py
# This script reads the downloaded Kaggle CSV files and populates the PostgreSQL database.

import os
import sys
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Add the parent directory to the path to allow imports from sibling folders
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.base import Base
# Import all models from both modules to ensure Base knows about them
from basketball import models as basketball_models
from core import models as core_models

# --- Configuration ---
DATABASE_URL = "postgresql://user:password@localhost:5432/field_day_db"
DATA_PATH = os.path.join(os.path.dirname(__file__), '..', 'basketball', 'data')

TEAMS_CSV = os.path.join(DATA_PATH, "TeamHistories.csv")
PLAYERS_CSV = os.path.join(DATA_PATH, "Players.csv")
GAMES_CSV = os.path.join(DATA_PATH, "Games.csv")
STATS_CSV = os.path.join(DATA_PATH, "PlayerStatistics.csv")

def create_tables(engine):
    print("Dropping all existing tables...")
    Base.metadata.drop_all(bind=engine)
    print("Creating new tables...")
    Base.metadata.create_all(bind=engine)
    print("Tables created successfully.")

def load_data():
    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()

    try:
        # --- FIX: Load Teams with more robust filtering to get only the current 30 teams ---
        print("\nLoading teams from TeamHistories.csv...")
        teams_df = pd.read_csv(TEAMS_CSV)
        
        # 1. Filter for NBA league and exclude all non-franchise teams like All-Star teams.
        teams_df = teams_df[
            (teams_df['league'] == 'NBA') &
            (teams_df['seasonActiveTill'] >= 2020) &
            (~teams_df['teamCity'].str.contains("All-Star", na=False)) &
            (~teams_df['teamName'].str.contains("Team", na=False)) &
            (~teams_df['teamName'].str.contains("All-Stars", na=False)) # Add this to catch "East/West NBA All-Stars"
        ].copy()

        # 2. Rename columns for consistency with our models
        teams_df.rename(columns={
            'teamId': 'id',
            'teamCity': 'city',
            'teamName': 'nickname',
            'teamAbbrev': 'abbreviation',
            'seasonFounded': 'year_founded'
        }, inplace=True)

        # 3. Create the full_name column
        teams_df['full_name'] = teams_df['city'] + " " + teams_df['nickname']

        # 4. Sort to ensure we get the latest info and drop duplicates to get a clean list
        teams_df.sort_values(by='seasonActiveTill', ascending=False, inplace=True)
        teams_df.drop_duplicates(subset=['id'], keep='first', inplace=True)
        teams_df.drop_duplicates(subset=['abbreviation'], keep='first', inplace=True)
        
        final_teams_df = teams_df[['id', 'full_name', 'abbreviation', 'nickname', 'city', 'year_founded']]
        final_teams_df.to_sql('basketball_teams', engine, if_exists='append', index=False)
        print(f"Loaded {len(final_teams_df)} teams.")

        valid_team_ids = set(final_teams_df['id'])
        valid_player_ids = set()

        # Load Players
        print("\nLoading players from Players.csv...")
        players_df = pd.read_csv(PLAYERS_CSV)
        players_df.rename(columns={'personId': 'id', 'firstName': 'first_name', 'lastName': 'last_name'}, inplace=True)
        players_df['full_name'] = players_df['first_name'] + " " + players_df['last_name']
        players_df.dropna(subset=['first_name', 'last_name'], inplace=True)
        valid_player_ids = set(players_df['id'])
        players_df[['id', 'full_name', 'first_name', 'last_name']].to_sql('basketball_players', engine, if_exists='append', index=False)
        print(f"Loaded {len(players_df)} players.")

        # Load Games
        print("\nLoading games from Games.csv...")
        games_df = pd.read_csv(GAMES_CSV, low_memory=False)
        games_df.rename(columns={'gameId': 'id', 'gameDate': 'game_date', 'hometeamId': 'home_team_id', 'awayteamId': 'away_team_id', 'homeScore': 'home_team_score', 'awayScore': 'away_team_score'}, inplace=True)
        
        original_game_count = len(games_df)
        games_df = games_df[games_df['home_team_id'].isin(valid_team_ids) & games_df['away_team_id'].isin(valid_team_ids)]
        print(f"  - Filtered out {original_game_count - len(games_df)} games with invalid teams.")

        games_df['game_date'] = pd.to_datetime(games_df['game_date']).dt.date
        games_df[['id', 'game_date', 'home_team_id', 'away_team_id', 'home_team_score', 'away_team_score']].to_sql('basketball_games', engine, if_exists='append', index=False)
        print(f"Loaded {len(games_df)} games.")

        all_teams = session.query(basketball_models.Team).all()
        team_name_to_id_map = {team.nickname.strip(): team.id for team in all_teams}
        games_map = {row.id: (row.home_team_id, row.away_team_id) for row in session.query(basketball_models.Game).all()}

        # Load Player Stats
        print("\nLoading player stats from PlayerStatistics.csv... (This may take a few minutes)")
        chunk_size = 50000
        total_stats_loaded = 0
        for i, chunk in enumerate(pd.read_csv(STATS_CSV, chunksize=chunk_size, low_memory=False)):
            print(f"  - Processing chunk {i + 1}...")
            chunk.rename(columns={
                'personId': 'player_id', 'gameId': 'game_id', 'points': 'points', 'reboundsTotal': 'rebounds',
                'assists': 'assists', 'steals': 'steals', 'blocks': 'blocks', 'turnovers': 'turnovers',
                'fieldGoalsAttempted': 'field_goals_attempted', 'fieldGoalsMade': 'field_goals_made',
                'threePointersAttempted': 'three_pointers_attempted', 'threePointersMade': 'three_pointers_made',
                'freeThrowsAttempted': 'free_throws_attempted', 'freeThrowsMade': 'free_throws_made',
                'foulsPersonal': 'fouls_personal', 'numMinutes': 'minutes_played',
                'playerteamName': 'team_nickname'
            }, inplace=True)

            chunk = chunk[chunk['player_id'].isin(valid_player_ids)]
            chunk['team_id'] = chunk['team_nickname'].str.strip().map(team_name_to_id_map)
            chunk.dropna(subset=['team_id'], inplace=True)
            chunk['team_id'] = chunk['team_id'].astype(int)

            def get_is_home(row):
                game_teams = games_map.get(row['game_id'])
                if not game_teams: return None
                home_team_id, _ = game_teams
                return row['team_id'] == home_team_id

            chunk['is_home'] = chunk.apply(get_is_home, axis=1)

            final_cols = [
                'player_id', 'game_id', 'team_id', 'is_home', 'points', 'rebounds', 'assists', 'steals', 'blocks',
                'turnovers', 'field_goals_attempted', 'field_goals_made', 'three_pointers_attempted',
                'three_pointers_made', 'free_throws_attempted', 'free_throws_made', 'fouls_personal', 'minutes_played'
            ]
            
            chunk_to_load = chunk[[col for col in final_cols if col in chunk.columns]]
            chunk_to_load.to_sql('basketball_player_game_stats', engine, if_exists='append', index=False)
            total_stats_loaded += len(chunk_to_load)
        
        print(f"Finished loading {total_stats_loaded} player stats.")
        print("\n--- Database has been successfully populated from CSV files! ---")

    except Exception as e:
        print(f"\nAn error occurred during data loading: {e}")
        print("Please ensure your CSV files are in the correct directory and the column names match.")
    finally:
        session.close()

if __name__ == "__main__":
    engine = create_engine(DATABASE_URL)
    create_tables(engine)
    load_data()

