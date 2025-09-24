# core/team_projection_engine.py
# This is the final, overhauled version of the team projection engine.
# It fixes the spread logic, handles the Moneyline winner name, and is more efficient.

import statistics
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from basketball.models import Team, Game, TeamGameStats

VALID_STATS = {
    "TEAM_POINTS": "points",
    "TEAM_REB": "rebounds",
    "TEAM_AST": "assists",
    "COMBINED_SCORE": "points",
    "SPREAD": "points",
    "MONEYLINE": "points"
}

def _calculate_team_averages(stats_list, prop_type):
    if not stats_list: return 0.0
    values = [getattr(s, prop_type, 0) or 0 for s in stats_list]
    return round(statistics.mean(values), 1) if values else 0.0

def _get_single_team_projection(db: Session, team_id: int, is_home: bool, prop_type: str = "points"):
    base_query = db.query(TeamGameStats).filter(TeamGameStats.team_id == team_id)
    recent_games_stats = base_query.join(Game).order_by(desc(Game.game_date)).limit(10).all()
    if not recent_games_stats:
        return {"error": f"No recent game data for team ID {team_id}"}
    
    home_stats = [s for s in recent_games_stats if s.is_home]
    away_stats = [s for s in recent_games_stats if not s.is_home]

    recent_avg = _calculate_team_averages(recent_games_stats, prop_type)
    home_avg = _calculate_team_averages(home_stats, prop_type)
    away_avg = _calculate_team_averages(away_stats, prop_type)

    weights = {'recent': 0.85, 'location': 0.15}
    projected = recent_avg * weights['recent']
    projected += (home_avg if is_home else away_avg) * weights['location']
    
    return {
        "projected_stat": round(projected, 1),
        "recent_values": [getattr(s, prop_type, 0) or 0 for s in recent_games_stats]
    }

def get_team_projection(db: Session, team_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: float = None, direction: str = None):
    # This is now the main entry point and handles all logic
    
    if prop_type in ["TEAM_POINTS", "TEAM_REB", "TEAM_AST"]:
        stat_col = VALID_STATS[prop_type]
        proj = _get_single_team_projection(db, team_id, is_home, stat_col)
        if "error" in proj: return proj
        
        recent_values = proj["recent_values"]
        stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
        likelihood = None
        if line is not None:
             hit_count = sum(1 for v in recent_values if v > line) if direction == 'OVER' else sum(1 for v in recent_values if v < line)
             percentage = round((hit_count / len(recent_values)) * 100) if recent_values else 0
             if percentage >= 80: text = "Near Guarantee"
             elif percentage >= 60: text = "Likely"
             elif percentage >= 40: text = "Possible"
             else: text = "Unlikely"
             likelihood = {"percentage": percentage, "text": text}

        return {
            "projected_stat": proj["projected_stat"],
            "lower_bound": round(max(0, proj["projected_stat"] - stdev), 1),
            "upper_bound": round(proj["projected_stat"] + stdev, 1),
            "likelihood": likelihood,
            "analysis": {} # Analysis not needed for simple stats
        }

    # --- Special Cases ---
    team_proj = _get_single_team_projection(db, team_id, is_home)
    opponent_proj = _get_single_team_projection(db, opponent_team_id, not is_home)

    if "error" in team_proj or "error" in opponent_proj:
        return {"error": "Could not retrieve data for one or both teams."}
    
    home_advantage = 2.0
    team_score = team_proj["projected_stat"] + (home_advantage if is_home else 0)
    opponent_score = opponent_proj["projected_stat"] + (0 if is_home else home_advantage)

    projected, winner_name = 0.0, None

    if prop_type == "COMBINED_SCORE":
        projected = team_score + opponent_score
    elif prop_type == "SPREAD":
        projected = team_score - opponent_score
    elif prop_type == "MONEYLINE":
        projected = team_score - opponent_score
        winner_name = db.query(Team.full_name).filter(Team.id == (team_id if projected > 0 else opponent_team_id)).scalar()

    likelihood = None
    if line is not None:
        if prop_type == "SPREAD":
            if (direction == 'OVER' and projected > line) or (direction == 'UNDER' and projected < line):
                percentage, text = (65, "Likely")
            else:
                percentage, text = (35, "Unlikely")
            likelihood = {"percentage": percentage, "text": text}
        elif prop_type == "MONEYLINE":
             is_team_predicted_winner = projected > 0
             did_user_pick_winner = (line == 1 and is_team_predicted_winner) or (line == 2 and not is_team_predicted_winner)
             percentage = 50 + (abs(projected) * 2) if did_user_pick_winner else 50 - (abs(projected) * 2)
             percentage = min(99, max(1, round(percentage)))
             if percentage >= 80: text = "Near Guarantee"
             elif percentage >= 60: text = "Likely"
             elif percentage >= 40: text = "Possible"
             else: text = "Unlikely"
             likelihood = {"percentage": percentage, "text": text}

    return {
        "projected_stat": round(projected, 1),
        "upper_bound": round(projected + 7, 1),
        "lower_bound": round(projected - 7, 1),
        "likelihood": likelihood,
        "analysis": {
            "team_projected_score": round(team_score, 1),
            "opponent_projected_score": round(opponent_score, 1),
            "winner_name": winner_name
        }
    }

