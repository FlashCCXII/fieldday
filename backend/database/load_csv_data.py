# database/load_csv_data.py
# This is the final, corrected version of the data loader.
# It populates all tables, including the new 'is_home' field.

import os
import sys
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError

# Add the parent directory ('backend') to path to allow imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.base import Base
from basketball.models import Player, Team, Game, PlayerGameStats, TeamGameStats
from core.models import User, Bet

# --- Database Connection ---
DATABASE_URL = "postgresql://user:password@localhost:5432/field_day_db"
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# --- File Paths ---
DATA_PATH = os.path.join(os.path.dirname(__file__), '..', 'basketball', 'data')
TEAMS_CSV = os.path.join(DATA_PATH, "TeamHistories.csv")
PLAYERS_CSV = os.path.join(DATA_PATH, "Players.csv")
GAMES_CSV = os.path.join(DATA_PATH, "Games.csv")
PLAYER_STATS_CSV = os.path.join(DATA_PATH, "PlayerStatistics.csv")
TEAM_STATS_CSV = os.path.join(DATA_PATH, "TeamStatistics.csv")

# --- Functions ---

def create_tables():
    print("Dropping all existing tables...")
    Base.metadata.drop_all(bind=engine)
    print("Creating new tables...")
    Base.metadata.create_all(bind=engine)
    print("Tables created successfully.\n")

def load_teams(db_session):
    print("Loading teams from TeamHistories.csv...")
    teams_df = pd.read_csv(TEAMS_CSV)
    
    CURRENT_TEAMS_ABBREV = [
        'ATL', 'BOS', 'BKN', 'CHA', 'CHI', 'CLE', 'DAL', 'DEN', 'DET', 'GSW',
        'HOU', 'IND', 'LAC', 'LAL', 'MEM', 'MIA', 'MIL', 'MIN', 'NOP', 'NYK',
        'OKC', 'ORL', 'PHI', 'PHX', 'POR', 'SAC', 'SAS', 'TOR', 'UTA', 'WAS'
    ]
    
    teams_df['teamAbbrev'] = teams_df['teamAbbrev'].str.strip()
    
    # Filter for only the 30 current teams
    teams_df = teams_df[teams_df['teamAbbrev'].isin(CURRENT_TEAMS_ABBREV)]
    
    # Get the most recent entry for each team to ensure correct names
    teams_df = teams_df.sort_values('seasonActiveTill', ascending=False)
    teams_df = teams_df.drop_duplicates(subset='teamAbbrev', keep='first')

    if len(teams_df) != 30:
         print(f"⚠️ WARNING: Found {len(teams_df)} teams, expected 30. Check abbreviations.")
    else:
        print("✅ All 30 teams loaded successfully.")

    teams_df = teams_df.rename(columns={
        'teamId': 'id', 'teamName': 'nickname', 'teamCity': 'city',
        'teamAbbrev': 'abbreviation', 'seasonFounded': 'year_founded'
    })
    teams_df['full_name'] = teams_df['city'].str.strip() + " " + teams_df['nickname'].str.strip()
    
    teams_to_load = teams_df[['id', 'full_name', 'abbreviation', 'nickname', 'city', 'year_founded']]
    teams_to_load.to_sql('basketball_teams', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(teams_to_load)} teams.\n")
    return teams_to_load['id'].tolist()


def load_players(db_session):
    print("Loading players from Players.csv...")
    players_df = pd.read_csv(PLAYERS_CSV)
    players_df.dropna(subset=['firstName', 'lastName'], inplace=True)
    
    # Rename columns before creating the new 'full_name' column
    players_df = players_df.rename(columns={'personId': 'id', 'firstName': 'first_name', 'lastName': 'last_name'})
    players_df['full_name'] = players_df['first_name'].str.strip() + ' ' + players_df['last_name'].str.strip()
    
    players_to_load = players_df[['id', 'full_name', 'first_name', 'last_name']]
    players_to_load.to_sql('basketball_players', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(players_to_load)} players.\n")


def load_games(db_session, valid_team_ids):
    print("Loading games from Games.csv...")
    games_df = pd.read_csv(GAMES_CSV, low_memory=False)
    original_count = len(games_df)
    
    games_df = games_df[games_df['hometeamId'].isin(valid_team_ids) & games_df['awayteamId'].isin(valid_team_ids)]
    print(f"  - Filtered out {original_count - len(games_df)} games with invalid teams.")
    
    games_df = games_df.rename(columns={
        'gameId': 'id', 'gameDate': 'game_date', 'hometeamId': 'home_team_id',
        'awayteamId': 'away_team_id', 'homeScore': 'home_team_score', 'awayScore': 'away_team_score'
    })
    games_to_load = games_df[['id', 'game_date', 'home_team_id', 'away_team_id', 'home_team_score', 'away_team_score']]
    games_to_load.to_sql('basketball_games', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(games_to_load)} games.\n")
    
    return set(games_to_load['id'])


def load_player_stats(db_session, valid_game_ids):
    print("Loading player stats from PlayerStatistics.csv... (This may take a few minutes)")
    chunk_size = 50000
    total_loaded = 0
    
    teams = db_session.query(Team).all()
    team_name_to_id = {team.nickname.strip(): team.id for team in teams}

    for i, chunk in enumerate(pd.read_csv(PLAYER_STATS_CSV, chunksize=chunk_size, low_memory=False)):
        print(f"  - Processing chunk {i + 1}...")
        
        chunk = chunk[chunk['gameId'].isin(valid_game_ids)].copy()
        chunk['team_id'] = chunk['playerteamName'].str.strip().map(team_name_to_id)
        chunk = chunk.dropna(subset=['team_id'])
        chunk['team_id'] = chunk['team_id'].astype(int)
        
        # Add is_home column
        chunk['is_home'] = chunk['home'] == 1

        chunk = chunk.rename(columns={
            'personId': 'player_id', 'gameId': 'game_id', 'points': 'points',
            'reboundsTotal': 'rebounds', 'assists': 'assists', 'steals': 'steals', 'blocks': 'blocks',
            'turnovers': 'turnovers', 'fieldGoalsAttempted': 'field_goals_attempted',
            'fieldGoalsMade': 'field_goals_made', 'threePointersAttempted': 'three_pointers_attempted',
            'threePointersMade': 'three_pointers_made', 'freeThrowsAttempted': 'free_throws_attempted',
            'freeThrowsMade': 'free_throws_made', 'numMinutes': 'minutes_played'
        })

        stats_to_load = chunk[['player_id', 'game_id', 'team_id', 'is_home', 'points', 'rebounds', 'assists',
                               'steals', 'blocks', 'turnovers', 'field_goals_attempted', 'field_goals_made',
                               'three_pointers_attempted', 'three_pointers_made', 'free_throws_attempted',
                               'free_throws_made', 'minutes_played']]
        stats_to_load.to_sql('basketball_player_game_stats', con=engine, if_exists='append', index=False)
        total_loaded += len(stats_to_load)

    print(f"Finished loading {total_loaded} player stats.\n")

def load_team_stats(db_session, valid_game_ids):
    print("Loading team stats from TeamStatistics.csv... (This may take a few minutes)")
    chunk_size = 50000
    total_loaded = 0
    
    for i, chunk in enumerate(pd.read_csv(TEAM_STATS_CSV, chunksize=chunk_size, low_memory=False)):
        print(f"  - Processing chunk {i + 1}...")
        
        chunk = chunk[chunk['gameId'].isin(valid_game_ids)].copy()

        # Add is_home column
        chunk['is_home'] = chunk['home'] == 1
        
        chunk = chunk.rename(columns={
            'teamId': 'team_id', 'gameId': 'game_id', 'teamScore': 'points', 'opponentScore': 'opponent_points',
            'assists': 'assists', 'reboundsTotal': 'rebounds', 'blocks': 'blocks', 'steals': 'steals',
            'fieldGoalsAttempted': 'field_goals_attempted', 'fieldGoalsMade': 'field_goals_made',
            'threePointersAttempted': 'three_pointers_attempted', 'threePointersMade': 'three_pointers_made',
            'freeThrowsAttempted': 'free_throws_attempted', 'freeThrowsMade': 'free_throws_made',
            'turnovers': 'turnovers'
        })
        
        insert_cols = ['team_id', 'game_id', 'is_home', 'points', 'opponent_points', 'assists', 'rebounds',
                       'blocks', 'steals', 'field_goals_attempted', 'field_goals_made',
                       'three_pointers_attempted', 'three_pointers_made',
                       'free_throws_attempted', 'free_throws_made', 'turnovers']
        stats_to_load = chunk[insert_cols]
        stats_to_load.to_sql('basketball_team_game_stats', con=engine, if_exists='append', index=False)
        total_loaded += len(stats_to_load)
    
    print(f"Finished loading {total_loaded} team stats.\n")


# --- Main ---
if __name__ == "__main__":
    db = SessionLocal()
    try:
        create_tables()
        valid_team_ids = load_teams(db)
        valid_game_ids = load_games(db, valid_team_ids)
        load_players(db)
        load_player_stats(db, valid_game_ids)
        load_team_stats(db, valid_game_ids)
        print("--- Database has been successfully populated from CSV files! ---")
    except Exception as e:
        print(f"\nAn error occurred during data loading: {e}")
    finally:
        db.close()

