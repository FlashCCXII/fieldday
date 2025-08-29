# core/projection_engine.py
# This file contains the core logic for calculating player stat projections.

import pandas as pd
from sqlalchemy.orm import Session
from datetime import datetime, timedelta

# Import our database models
from basketball.models import Player, Team, Game, PlayerGameStats

def calculate_game_score(row: pd.Series) -> float:
    """
    Calculates the Hollinger Game Score from a series of player stats.
    Formula: PTS + 0.4*FGM - 0.7*FGA - 0.4*(FTA - FTM) + 0.7*OREB + 0.3*DREB + STL + 0.7*AST + 0.7*BLK - 0.4*PF - TOV
    """
    try:
        # We need to get all the components from the row.
        # The Kaggle dataset uses 'rebounds' for total, so we'll estimate OREB/DREB.
        # A common estimate is that 30% of rebounds are offensive.
        oreb = row.get('rebounds', 0) * 0.3 
        dreb = row.get('rebounds', 0) * 0.7

        score = (
            row.get('points', 0) +
            (0.4 * row.get('field_goals_made', 0)) -
            (0.7 * row.get('field_goals_attempted', 0)) -
            (0.4 * (row.get('free_throws_attempted', 0) - row.get('free_throws_made', 0))) +
            (0.7 * oreb) +
            (0.3 * dreb) +
            row.get('steals', 0) +
            (0.7 * row.get('assists', 0)) +
            (0.7 * row.get('blocks', 0)) -
            (0.4 * 0) - # Personal Fouls not in this dataset, so we use 0
            row.get('turnovers', 0)
        )
        return round(score, 2)
    except Exception:
        return 0.0

def get_player_projection(db: Session, player_id: int, opponent_team_id: int, prop_type: str):
    """
    Calculates a weighted projection for a given player, opponent, and stat.
    """
    print(f"Calculating projection for player {player_id} vs team {opponent_team_id} for prop '{prop_type}'...")

    # --- Step 1: Query all historical game stats for the player ---
    player_stats_query = db.query(PlayerGameStats).filter(PlayerGameStats.player_id == player_id)
    all_stats_df = pd.read_sql(player_stats_query.statement, db.bind)

    if all_stats_df.empty:
        return {"error": "No historical data found for this player."}

    # --- Step 2: Separate the data into relevant buckets ---
    
    # Bucket 1: Recent Performance (last 10 games)
    recent_games_df = all_stats_df.sort_values(by='game_id', ascending=False).head(10)

    # Bucket 2: Performance vs. Specific Opponent
    # We need to join with the 'games' table to find the opponent
    games_query = db.query(Game)
    games_df = pd.read_sql(games_query.statement, db.bind)
    
    # Merge the player's stats with game data to find the opponent
    merged_df = pd.merge(all_stats_df, games_df, left_on='game_id', right_on='id')
    
    # Find games where the opponent matches
    vs_opponent_df = merged_df[
        ((merged_df['home_team_id'] == opponent_team_id) | (merged_df['away_team_id'] == opponent_team_id))
    ]
    
    # --- New: Limit to the last 4 games against this opponent ---
    vs_opponent_df = vs_opponent_df.sort_values(by='game_id', ascending=False).head(4)

    # --- Step 3: Calculate the weighted average ---
    
    # Define our weights
    recent_game_weight = 0.60  # 60%
    vs_opponent_weight = 0.40  # 40%

    # Get the average stat from each bucket
    recent_avg = recent_games_df[prop_type].mean()
    opponent_avg = vs_opponent_df[prop_type].mean()

    # Handle cases where there's no data in a bucket (e.g., never played the opponent)
    if pd.isna(opponent_avg) or opponent_avg == 0:
        # If no history vs opponent, base projection entirely on recent performance
        projected_stat = recent_avg
    else:
        # Calculate the final weighted projection
        projected_stat = (recent_avg * recent_game_weight) + (opponent_avg * vs_opponent_weight)

    # --- Step 4: Calculate Upper and Lower Bounds using Game Score ---
    
    # Combine the dataframes used for the projection
    projection_pool_df = pd.concat([recent_games_df, vs_opponent_df]).drop_duplicates()
    
    # Calculate Game Score for each game in the pool
    projection_pool_df['game_score'] = projection_pool_df.apply(calculate_game_score, axis=1)
    
    # Calculate the standard deviation of the game scores
    game_score_std_dev = projection_pool_df['game_score'].std()
    
    # A simple way to estimate bounds: use a fraction of the standard deviation
    # We can refine this logic later
    bound_modifier = game_score_std_dev * 0.25 

    return {
        "projected_stat": round(projected_stat, 2),
        "upper_bound": round(projected_stat + bound_modifier, 2),
        "lower_bound": round(max(0, projected_stat - bound_modifier), 2), # Ensure lower bound isn't negative
        "analysis": {
            "recent_avg": round(recent_avg, 2),
            "vs_opponent_avg": round(opponent_avg, 2) if not pd.isna(opponent_avg) else "N/A",
            "games_in_pool": len(projection_pool_df)
        }
    }

