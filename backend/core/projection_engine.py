# core/projection_engine.py
# This version incorporates home/away data and rounds all results to one decimal place.

import statistics
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc, func, or_

# Import all models to ensure relationships are clear
from basketball.models import Player, Team, Game, PlayerGameStats
from core.models import User, Bet

VALID_STATS = {
    "PTS": "points", "REB": "rebounds", "AST": "assists", "STL": "steals", 
    "BLK": "blocks", "FGM": "field_goals_made", "FGA": "field_goals_attempted",
    "3PM": "three_pointers_made", "3PA": "three_pointers_attempted", "TOV": "turnovers"
}

def get_player_projection(db: Session, player_id: int, opponent_team_id: int, prop_type: str, line: float = None, direction: str = None, is_home: bool = True):
    """
    Calculates a player projection with home/away splits and optional likelihood.
    """
    stat_col = VALID_STATS.get(prop_type)
    if not stat_col:
        return {"error": f"Invalid prop_type '{prop_type}'. Use one of: {', '.join(VALID_STATS.keys())}"}

    # --- Base query for player's game stats ---
    base_query = (
        db.query(PlayerGameStats)
        .filter(PlayerGameStats.player_id == player_id)
        .filter(PlayerGameStats.minutes_played > 0)  # Exclude DNP/0-min games
    )

    # --- Recent 10 (order by actual game date, then limit) ---
    recent_games_stats = base_query.join(Game).order_by(desc(Game.game_date)).limit(10).all()
    if not recent_games_stats:
        return {"error": f"No recent game data found for player ID {player_id}"}

    # --- Last 4 vs Opponent (independent of player's current team) ---
    opponent_games_stats = (
        base_query.join(Game)
        .filter(or_(
            (Game.home_team_id == opponent_team_id) & (PlayerGameStats.team_id != opponent_team_id),
            (Game.away_team_id == opponent_team_id) & (PlayerGameStats.team_id != opponent_team_id)
        ))
        .order_by(desc(Game.game_date))
        .limit(4)
        .all()
    )

    # --- Calculate Averages ---
    get_stat = lambda s: getattr(s, stat_col, 0) or 0

    recent_values = [get_stat(s) for s in recent_games_stats]
    recent_avg = statistics.mean(recent_values) if recent_values else 0.0

    opp_values = [get_stat(s) for s in opponent_games_stats]
    vs_opponent_avg = statistics.mean(opp_values) if opp_values else None

    # --- Home/Away Averages (from the recent 10 games pool) ---
    home_values = [get_stat(s) for s in recent_games_stats if s.is_home]
    away_values = [get_stat(s) for s in recent_games_stats if not s.is_home]
    home_avg = statistics.mean(home_values) if home_values else None
    away_avg = statistics.mean(away_values) if away_values else None

    # --- Weighted projection ---
    weights = {'recent': 0.5, 'opponent': 0.3, 'location': 0.2}
    total_weight = weights['recent']
    
    projected = recent_avg * weights['recent']
    
    if vs_opponent_avg is not None:
        projected += vs_opponent_avg * weights['opponent']
        total_weight += weights['opponent']
        
    location_avg = home_avg if is_home else away_avg
    if location_avg is not None:
        projected += location_avg * weights['location']
        total_weight += weights['location']
    
    # Normalize the projection
    projected /= total_weight
    
    # --- Bounds from recent-game stdev ---
    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    lower = max(0, projected - (stdev * 0.75))
    upper = projected + (stdev * 0.75)

    # --- Likelihood Calculation (if line is provided) ---
    likelihood = None
    if line is not None and direction is not None and stdev > 0:
        z_score = (line - projected) / stdev
        if direction.upper() == 'OVER':
            percentage = (1 - statistics.NormalDist().cdf(z_score)) * 100
        else: # UNDER
            percentage = statistics.NormalDist().cdf(z_score) * 100
        
        if percentage >= 80: text = "Near Guarantee"
        elif percentage >= 60: text = "Likely"
        elif percentage >= 40: text = "Possible"
        else: text = "Unlikely"
        likelihood = {"percentage": round(percentage), "text": text}

    return {
        "projected_stat": round(projected, 1),
        "upper_bound": round(upper, 1),
        "lower_bound": round(lower, 1),
        "analysis": {
            "recent_avg": round(recent_avg, 1),
            "vs_opponent_avg": round(vs_opponent_avg, 1) if vs_opponent_avg is not None else "N/A",
            "home_avg": round(home_avg, 1) if home_avg is not None else "N/A",
            "away_avg": round(away_avg, 1) if away_avg is not None else "N/A",
            "games_in_pool": len(recent_values) + len(opp_values),
        },
        "likelihood": likelihood
    }

