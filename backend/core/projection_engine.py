# core/projection_engine.py
# This file contains the core logic for calculating player projections.
# This version is updated to handle all new prop types and ensure lower bound is not negative.

import statistics
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc, func, or_

# Import all models to ensure relationships are clear
from basketball.models import Player, Team, Game, PlayerGameStats
from core.models import User, Bet

# --- UPDATED: Added all new stat types and their database column names ---
VALID_STATS = {
    "points": "points",
    "rebounds": "rebounds",
    "assists": "assists",
    "steals": "steals",
    "blocks": "blocks",
    "fgm": "field_goals_made",
    "fga": "field_goals_attempted",
    "3pm": "three_pointers_made",
    "3pa": "three_pointers_attempted",
    "turnovers": "turnovers",
}

def get_player_projection(db: Session, player_id: int, opponent_team_id: int, prop_type: str):
    """
    Projection = weighted avg of recent form (last 10) and last 4 vs opponent, with simple bounds.
    - Recent 10 = player's last 10 games by game_date (no team restriction)
    - Vs Opponent = player's last 4 games where opponent_team_id was either home or away team
    """
    stat_col = VALID_STATS.get((prop_type or "").lower())
    if not stat_col or not hasattr(PlayerGameStats, stat_col):
        return {"error": f"Invalid prop_type '{prop_type}'. Use one of: {', '.join(VALID_STATS.keys())}"}

    # --- Recent 10 (order by actual game date, then limit) ---
    recent_games_stats = (
        db.query(PlayerGameStats)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(PlayerGameStats.player_id == player_id)
        .filter(PlayerGameStats.minutes_played > 0)
        .order_by(desc(Game.game_date))
        .limit(10)
        .all()
    )
    if not recent_games_stats:
        return {"error": f"No recent game data found for player ID {player_id}"}

    # --- Last 4 vs Opponent (independent of player's current team) ---
    opponent_games_stats = (
        db.query(PlayerGameStats)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(PlayerGameStats.player_id == player_id)
        .filter(PlayerGameStats.minutes_played > 0)
        .filter(or_(Game.home_team_id == opponent_team_id, Game.away_team_id == opponent_team_id))
        .order_by(desc(Game.game_date))
        .limit(4)
        .all()
    )

    # --- Calculate Averages ---
    get_stat = lambda s: getattr(s, stat_col, 0) or 0

    recent_values = [get_stat(s) for s in recent_games_stats]
    recent_avg = round(statistics.mean(recent_values), 2) if recent_values else 0.0

    opp_values = [get_stat(s) for s in opponent_games_stats]
    vs_opponent_avg = round(statistics.mean(opp_values), 2) if opp_values else "N/A"
    
    # --- Home/Away Splits ---
    home_values = [get_stat(s) for s in recent_games_stats if s.game.home_team_id == s.team_id]
    away_values = [get_stat(s) for s in recent_games_stats if s.game.away_team_id == s.team_id]
    home_avg = round(statistics.mean(home_values), 2) if home_values else "N/A"
    away_avg = round(statistics.mean(away_values), 2) if away_values else "N/A"


    # --- Weighted projection ---
    if isinstance(vs_opponent_avg, (int, float)) and vs_opponent_avg >= 0:
        projected = (recent_avg * 0.6) + (vs_opponent_avg * 0.4)
    else:
        projected = recent_avg

    # --- Bounds from recent-game stdev ---
    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    # --- UPDATED: Ensure lower bound is never less than 0 ---
    lower = max(0, projected - (stdev * 0.75))
    upper = projected + (stdev * 0.75)

    return {
        "projected_stat": round(projected, 2),
        "upper_bound": round(upper, 2),
        "lower_bound": round(lower, 2),
        "analysis": {
            "recent_avg": recent_avg,
            "vs_opponent_avg": vs_opponent_avg,
            "home_avg": home_avg,
            "away_avg": away_avg,
            "games_in_pool": len(recent_values) + len(opp_values),
        },
    }

