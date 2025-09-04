# core/team_projection_engine.py
# This file contains the core logic for calculating team projections.
# This version is fully updated to handle all team prop types, including Spread and Moneyline.

import statistics
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

# Import all models to ensure relationships are clear
from basketball.models import Team, Game, TeamGameStats

# --- Helper Functions ---

def _calculate_team_averages(stats_list, prop_type):
    """Helper to calculate the average for a specific stat from a list of game stats."""
    if not stats_list:
        return 0.0
    
    values = [getattr(s, prop_type, 0) or 0 for s in stats_list]
    return round(statistics.mean(values), 1) if values else 0.0


def _get_single_team_projection(db: Session, team_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: float, direction: str):
    """
    Calculates a projection for a single team stat (e.g., TEAM_POINTS).
    This function is now a helper for the main get_team_projection function.
    """
    # Base query for all team stats
    base_query = db.query(TeamGameStats).filter(TeamGameStats.team_id == team_id)

    # --- Recent 10 Games ---
    recent_games_stats = base_query.join(Game).order_by(desc(Game.game_date)).limit(10).all()
    if not recent_games_stats:
        return {"error": f"No recent game data found for team ID {team_id}"}

    # --- Last 4 vs Opponent ---
    opponent_games_stats = base_query.join(Game).filter(
        or_(
            (Game.home_team_id == team_id) & (Game.away_team_id == opponent_team_id),
            (Game.away_team_id == team_id) & (Game.home_team_id == opponent_team_id)
        )
    ).order_by(desc(Game.game_date)).limit(4).all()
    
    # --- Home/Away Splits (from recent 10 games) ---
    home_stats = [s for s in recent_games_stats if s.is_home]
    away_stats = [s for s in recent_games_stats if not s.is_home]

    # --- Calculate Averages ---
    recent_avg = _calculate_team_averages(recent_games_stats, prop_type)
    vs_opponent_avg = _calculate_team_averages(opponent_games_stats, prop_type) if opponent_games_stats else "N/A"
    home_avg = _calculate_team_averages(home_stats, prop_type)
    away_avg = _calculate_team_averages(away_stats, prop_type)

    # --- Weighted Projection ---
    weights = {'recent': 0.6, 'opponent': 0.25, 'location': 0.15}
    
    # Start with recent performance
    projected = recent_avg * weights['recent']
    
    # Add opponent history if available
    if isinstance(vs_opponent_avg, (int, float)):
        projected += vs_opponent_avg * weights['opponent']
    else: # If no opponent history, give more weight to recent form
        projected += recent_avg * weights['opponent'] 
        
    # Add home/away performance
    location_avg = home_avg if is_home else away_avg
    projected += location_avg * weights['location']

    # --- Bounds & Likelihood ---
    recent_values = [getattr(s, prop_type, 0) or 0 for s in recent_games_stats]
    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    lower = max(0, projected - stdev)
    upper = projected + stdev
    
    likelihood = None
    if line is not None and direction is not None:
        total_games = len(recent_values)
        if total_games > 0:
            if direction == 'OVER':
                hit_count = sum(1 for v in recent_values if v > line)
            else: # UNDER
                hit_count = sum(1 for v in recent_values if v < line)
            
            percentage = round((hit_count / total_games) * 100)
            
            if percentage >= 80: text = "Near Guarantee"
            elif percentage >= 60: text = "Likely"
            elif percentage >= 40: text = "Possible"
            else: text = "Unlikely"
            
            likelihood = {"percentage": percentage, "text": text}

    return {
        "projected_stat": round(projected, 1),
        "upper_bound": round(upper, 1),
        "lower_bound": round(lower, 1),
        "likelihood": likelihood,
        "analysis": {
            "recent_avg": recent_avg,
            "vs_opponent_avg": vs_opponent_avg,
            "home_avg": home_avg,
            "away_avg": away_avg,
            "games_in_pool": len(recent_values) + (len(opponent_games_stats) if opponent_games_stats else 0),
        }
    }


def get_team_projection(db: Session, team_id: int, opponent_team_id: int, prop_type: str, line: float, direction: str, is_home: bool):
    """
    Main function to route team projections. Handles special cases like SPREAD and MONEYLINE.
    """
    if prop_type in ["TEAM_POINTS", "TEAM_REB", "TEAM_AST"]:
        stat_col_map = {
            "TEAM_POINTS": "points",
            "TEAM_REB": "rebounds",
            "TEAM_AST": "assists"
        }
        return _get_single_team_projection(db, team_id, opponent_team_id, stat_col_map[prop_type], is_home, line, direction)
    
    elif prop_type == "COMBINED_SCORE":
        team1_proj = _get_single_team_projection(db, team_id, opponent_team_id, "points", is_home, None, None)
        team2_proj = _get_single_team_projection(db, opponent_team_id, team_id, "points", not is_home, None, None)

        if "error" in team1_proj or "error" in team2_proj:
            return {"error": "Could not retrieve data for one or both teams."}

        projected = team1_proj["projected_stat"] + team2_proj["projected_stat"]
        lower = team1_proj["lower_bound"] + team2_proj["lower_bound"]
        upper = team1_proj["upper_bound"] + team2_proj["upper_bound"]
        
        likelihood = None
        if line is not None and direction is not None:
             # A simple likelihood for combined score could just compare the projection to the line
            if (direction == 'OVER' and projected > line) or (direction == 'UNDER' and projected < line):
                percentage = 65 # Default "Likely"
                text = "Likely"
            else:
                percentage = 35 # Default "Unlikely"
                text = "Unlikely"
            likelihood = {"percentage": percentage, "text": text}

        return {
            "projected_stat": round(projected, 1),
            "upper_bound": round(upper, 1),
            "lower_bound": round(lower, 1),
            "likelihood": likelihood,
            "analysis": {
                "team_projected_score": team1_proj["projected_stat"],
                "opponent_projected_score": team2_proj["projected_stat"]
            },
        }
        
    elif prop_type in ["SPREAD", "MONEYLINE"]:
        team_proj = _get_single_team_projection(db, team_id, opponent_team_id, "points", is_home, None, None)
        opponent_proj = _get_single_team_projection(db, opponent_team_id, team_id, "points", not is_home, None, None)
        
        if "error" in team_proj or "error" in opponent_proj:
            return {"error": "Could not retrieve data for one or both teams."}
            
        home_advantage = 2.5 # Common home court advantage in points
        
        team_adjusted_score = team_proj["projected_stat"] + (home_advantage if is_home else -home_advantage)
        opponent_adjusted_score = opponent_proj["projected_stat"] + (-home_advantage if is_home else home_advantage)

        projected_spread = team_adjusted_score - opponent_adjusted_score
        
        likelihood = None
        if prop_type == "SPREAD" and line is not None:
            # If line is +10.5, team needs to lose by less than 10.5 (or win)
            # Projected spread of -5 would mean they are projected to win by 5, which covers +10.5
            if (direction == 'OVER' and projected_spread > line) or (direction == 'UNDER' and projected_spread < line):
                 percentage, text = (65, "Likely")
            else:
                 percentage, text = (35, "Unlikely")
            likelihood = {"percentage": percentage, "text": text}

        elif prop_type == "MONEYLINE":
             # 'line' for moneyline is which team is picked to win: 1 for main team, 2 for opponent
             # 'direction' isn't used here but required by function signature
             is_team_predicted_winner = projected_spread > 0
             did_user_pick_winner = (line == 1 and is_team_predicted_winner) or (line == 2 and not is_team_predicted_winner)
             
             if did_user_pick_winner:
                 percentage, text = (abs(projected_spread) * 4 + 50, "Likely") # Scale likelihood by spread size
             else:
                 percentage, text = 50 - (abs(projected_spread) * 4), "Unlikely"
             
             percentage = min(99, max(1, round(percentage))) # Clamp between 1-99
             if percentage >= 80: text = "Near Guarantee"
             elif percentage < 40: text = "Unlikely"

             likelihood = {"percentage": percentage, "text": text}

        return {
            "projected_stat": round(projected_spread, 1),
            "upper_bound": round(projected_spread + 10, 1), # Placeholder bounds for spread
            "lower_bound": round(projected_spread - 10, 1),
            "likelihood": likelihood,
            "analysis": {
                 # Ensure all fields are present, even if None
                "recent_avg": None, "vs_opponent_avg": None, "home_avg": None,
                "away_avg": None, "games_in_pool": None,
                "team_projected_score": round(team_adjusted_score, 1),
                "opponent_projected_score": round(opponent_adjusted_score, 1)
            },
        }

    return {"error": "Invalid team prop type"}

