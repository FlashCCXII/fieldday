# database/load_csv_data.py
# This script reads the downloaded Kaggle CSV files and populates the PostgreSQL database.

import sys
import os
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Add the parent directory ('backend') to the path to allow imports from sibling folders
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import the single Base and all models to register them
from database.base import Base
from core.models import User, Bet
from basketball.models import Team, Player, Game, PlayerGameStats

# --- Database Connection ---
DATABASE_URL = "postgresql://user:password@localhost:5432/field_day_db"
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# --- Path to your CSV files ---
DATA_PATH = os.path.join(os.path.dirname(__file__), '..', 'basketball', 'data')
TEAMS_CSV = os.path.join(DATA_PATH, 'TeamHistories.csv')
PLAYERS_CSV = os.path.join(DATA_PATH, 'Players.csv')
GAMES_CSV = os.path.join(DATA_PATH, 'Games.csv')
STATS_CSV = os.path.join(DATA_PATH, 'PlayerStatistics.csv')

def create_tables():
    """Drops and recreates all tables to ensure a clean slate."""
    print("Dropping all existing tables...")
    Base.metadata.drop_all(bind=engine)
    
    print("Creating new tables...")
    Base.metadata.create_all(bind=engine)
    print("Tables created successfully.")

def load_data_from_csv(db_session):
    """Loads all data from the CSV files into the database."""
    try:
        # --- Load Teams ---
        print("\nLoading teams from TeamHistories.csv...")
        teams_df = pd.read_csv(TEAMS_CSV)
        
        teams_df = teams_df[teams_df['league'] == 'NBA'].copy()
        teams_df['teamAbbrev'] = teams_df['teamAbbrev'].str.strip()
        
        # Drop duplicates based on the team ID to ensure primary key uniqueness
        teams_df = teams_df.sort_values('seasonFounded', ascending=False).drop_duplicates(subset='teamId', keep='first')
        
        # Add a second drop_duplicates call to ensure abbreviation uniqueness
        teams_df = teams_df.drop_duplicates(subset='teamAbbrev', keep='first')

        teams_df.rename(columns={
            'teamId': 'id', 'teamAbbrev': 'abbreviation',
            'teamName': 'nickname', 'teamCity': 'city', 
            'seasonFounded': 'year_founded'
        }, inplace=True)
        teams_df['full_name'] = teams_df['city'] + ' ' + teams_df['nickname']
        
        model_columns = [c.name for c in Team.__table__.columns if c.name in teams_df.columns]
        teams_df = teams_df[model_columns]
        teams_df.to_sql('basketball_teams', con=engine, if_exists='append', index=False)
        print(f"Loaded {len(teams_df)} teams.")

        # --- Load Players ---
        print("\nLoading players from Players.csv...")
        players_df = pd.read_csv(PLAYERS_CSV)
        
        # --- FIX: Drop rows with missing names before creating full_name ---
        players_df.dropna(subset=['firstName', 'lastName'], inplace=True)

        players_df['full_name'] = players_df['firstName'] + ' ' + players_df['lastName']
        players_df.rename(columns={'personId': 'id'}, inplace=True)
        
        model_columns = [c.name for c in Player.__table__.columns if c.name in players_df.columns]
        players_df = players_df[model_columns]
        players_df.to_sql('basketball_players', con=engine, if_exists='append', index=False)
        print(f"Loaded {len(players_df)} players.")

        # --- Load Games ---
        print("\nLoading games from Games.csv...")
        games_df = pd.read_csv(GAMES_CSV)
        games_df.rename(columns={
            'gameId': 'id', 'gameDate': 'game_date', 'hometeamId': 'home_team_id',
            'awayteamId': 'away_team_id', 'homeScore': 'home_team_score', 
            'awayScore': 'away_team_score'
        }, inplace=True)
        games_df['game_date'] = pd.to_datetime(games_df['game_date'])
        
        model_columns = [c.name for c in Game.__table__.columns if c.name in games_df.columns]
        games_df = games_df[model_columns]
        games_df.to_sql('basketball_games', con=engine, if_exists='append', index=False)
        print(f"Loaded {len(games_df)} games.")

        # --- Load Player Game Stats ---
        print("\nLoading player stats from PlayerStatistics.csv... (This may take a few minutes)")
        chunk_size = 50000
        for i, chunk in enumerate(pd.read_csv(STATS_CSV, chunksize=chunk_size)):
            print(f"  - Loading chunk {i+1}...")
            chunk.rename(columns={
                'personId': 'player_id', 'gameId': 'game_id',
                'points': 'points', 'reboundsTotal': 'rebounds', 'assists': 'assists', 
                'steals': 'steals', 'blocks': 'blocks', 'turnovers': 'turnovers', 
                'fieldGoalsAttempted': 'field_goals_attempted', 'fieldGoalsMade': 'field_goals_made', 
                'threePointersAttempted': 'three_pointers_attempted', 'threePointersMade': 'three_pointers_made', 
                'freeThrowsAttempted': 'free_throws_attempted', 'freeThrowsMade': 'free_throws_made', 
                'numMinutes': 'minutes_played'
            }, inplace=True)
            
            model_columns = [c.name for c in PlayerGameStats.__table__.columns if c.name in chunk.columns]
            chunk = chunk[model_columns]
            chunk.to_sql('basketball_player_game_stats', con=engine, if_exists='append', index=False)
        print("Finished loading player stats.")

    except Exception as e:
        print(f"\nAn error occurred during data loading: {e}")
        print("Please ensure your CSV files are in the correct directory and the column names match.")

if __name__ == "__main__":
    create_tables()
    db = SessionLocal()
    try:
        load_data_from_csv(db)
        print("\n--- Database has been successfully populated from CSV files! ---")
    finally:
        db.close()


# This script reads the downloaded Kaggle CSV files and populates the SQLite database.
# It assumes the CSV files are in the 'backend/basketball/data' directory.
# The script creates tables, reads the CSV files, and populates the database.
# It also handles any exceptions that may occur during the loading process.
# Make sure to adjust the DATABASE_URL and CSV file paths as needed.
# This script is intended to be run from the command line.
# Ensure you have the necessary permissions to create and write to the database.