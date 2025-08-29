# basketball/scraper.py
# This file contains the functions responsible for fetching basketball data
# using the official nba_api library for improved reliability and speed.
# This version removes proxy logic and relies on monthly chunks and retries.

import pandas as pd
import time
from datetime import datetime, timedelta
import os
import calendar

# --- Imports from the new nba_api library ---
from nba_api.stats.static import teams, players
from nba_api.stats.endpoints import playergamelog
# Import more specific exceptions for robust error handling
from requests.exceptions import ReadTimeout, ConnectionError, ProxyError

# --- Configuration ---
CURRENT_SEASON_YEAR = 2024
CURRENT_SEASON_STR = f"{CURRENT_SEASON_YEAR-1}-{str(CURRENT_SEASON_YEAR)[-2:]}"
LAST_RUN_DATE_FILE = 'last_run_date.txt'
MAX_RETRIES = 3 # Number of times to retry a failed request for a player

# --- HTTP Headers to mimic a real browser ---
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'en-US,en;q=0.9',
    'Referer': 'https://www.nba.com/',
    'Connection': 'keep-alive',
    'x-nba-stats-origin': 'stats',
    'x-nba-stats-token': 'true'
}


def scrape_teams():
    """Fetches all NBA teams using the nba_api static endpoint."""
    print("Fetching all teams from nba_api...")
    try:
        nba_teams = teams.get_teams()
        teams_df = pd.DataFrame(nba_teams)
        teams_df = teams_df[['id', 'full_name', 'abbreviation']]
        print(f"Successfully fetched {len(teams_df)} teams.")
        return teams_df
    except Exception as e:
        print(f"An error occurred while fetching teams from nba_api: {e}")
        return pd.DataFrame()


def scrape_all_player_gamelogs(season_str: str):
    """
    Scrapes player game logs with incremental updates, retries, and monthly chunks.
    """
    is_full_scrape = not os.path.exists(LAST_RUN_DATE_FILE)

    try:
        nba_players = players.get_players()
        active_players = [p for p in nba_players if p['is_active']]
        
        # --- TESTING: Limit to the first 10 players for a small-scale test ---
        active_players = active_players[:10]
        # --- END OF TEST ---

        player_count = len(active_players)

        if player_count == 0:
            print("Could not fetch player list. Aborting.")
            return []

        print(f"\nFound {player_count} active players. Scraping game logs...")
        all_gamelogs_list_of_dfs = []

        for i, player in enumerate(active_players):
            player_id = player['id']
            player_name = player['full_name']
            
            print(f"Scraping logs for {player_name} ({i + 1}/{player_count})...")
            
            player_dfs = []
            if is_full_scrape:
                print(f"  Performing full scrape for {player_name} month by month...")
                season_months = [
                    (10, CURRENT_SEASON_YEAR - 1), (11, CURRENT_SEASON_YEAR - 1), (12, CURRENT_SEASON_YEAR - 1),
                    (1, CURRENT_SEASON_YEAR), (2, CURRENT_SEASON_YEAR), (3, CURRENT_SEASON_YEAR),
                    (4, CURRENT_SEASON_YEAR), (5, CURRENT_SEASON_YEAR), (6, CURRENT_SEASON_YEAR)
                ]
                for month, year in season_months:
                    _, last_day = calendar.monthrange(year, month)
                    date_from, date_to = f"{year}-{month:02d}-01", f"{year}-{month:02d}-{last_day}"
                    
                    monthly_log_df = _fetch_gamelog_with_retries(player_id, season_str, date_from, date_to)
                    if monthly_log_df is not None and not monthly_log_df.empty:
                        player_dfs.append(monthly_log_df)
            else:
                with open(LAST_RUN_DATE_FILE, 'r') as f:
                    date_from = (datetime.strptime(f.read().strip(), '%Y-%m-%d') + timedelta(days=1)).strftime('%Y-%m-%d')
                
                incremental_log_df = _fetch_gamelog_with_retries(player_id, season_str, date_from, None)
                if incremental_log_df is not None and not incremental_log_df.empty:
                    player_dfs.append(incremental_log_df)
            
            if player_dfs:
                # Combine all data for THIS player and add their info
                full_player_df = pd.concat(player_dfs, ignore_index=True)
                full_player_df['PLAYER_NAME'] = player_name
                full_player_df['PLAYER_ID_API'] = player_id
                all_gamelogs_list_of_dfs.append(full_player_df)

        with open(LAST_RUN_DATE_FILE, 'w') as f:
            f.write(datetime.now().strftime('%Y-%m-%d'))
        print(f"\nFinished scraping. Updated last run date.")
        
        return all_gamelogs_list_of_dfs

    except Exception as e:
        print(f"A major error occurred during the player scraping process: {e}")
        return []

def _fetch_gamelog_with_retries(player_id, season_str, date_from, date_to):
    """
    A helper function to fetch a player's game log for a specific date range with retries.
    """
    for attempt in range(MAX_RETRIES):
        try:
            # Removed the proxy argument from this call
            gamelog = playergamelog.PlayerGameLog(
                player_id=player_id, season=season_str, date_from_nullable=date_from,
                date_to_nullable=date_to, timeout=60, headers=HEADERS
            )
            time.sleep(1.5) # Increased sleep time as a fallback
            return gamelog.get_data_frames()[0]
        except (ReadTimeout, ConnectionError, ProxyError) as e:
            wait_time = 5 * (attempt + 1)
            print(f"    - Attempt {attempt + 1}/{MAX_RETRIES} failed with error: {e}. Waiting {wait_time}s.")
            time.sleep(wait_time)
        except Exception as e:
            print(f"    - An unexpected error occurred: {e}. Skipping this request.")
            return None
    
    print(f"    - All {MAX_RETRIES} retries failed for player {player_id} in this date range. Skipping.")
    return None
