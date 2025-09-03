# core/team_projection_engine.py
# This file contains the logic for calculating team-level projections.
# This version is refactored to handle the new SPREAD projection type.

import statistics
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_, func

from basketball.models import Game, TeamGameStats

# Define valid prop types and their corresponding database columns
VALID_TEAM_STATS = {
    "TEAM_POINTS": "points",
    "TEAM_REB": "rebounds",
    "TEAM_AST": "assists",
    "COMBINED_SCORE": "combined_score",
    "SPREAD": "spread", # Added spread
}

def _calculate_single_team_projection(db: Session, team_id: int, opponent_team_id: int, stat_col: str):
    """Helper function to calculate a single stat projection for one team."""
    
    # Recent 10 games for the team
    recent_games_stats = db.query(TeamGameStats).filter(TeamGameStats.team_id == team_id).join(Game).order_by(desc(Game.game_date)).limit(10).all()
    
    # Last 4 games vs opponent
    opponent_games_stats = (
        db.query(TeamGameStats)
        .join(Game)
        .filter(TeamGameStats.team_id == team_id)
        .filter(or_(Game.home_team_id == opponent_team_id, Game.away_team_id == opponent_team_id))
        .order_by(desc(Game.game_date))
        .limit(4)
        .all()
    )

    if not recent_games_stats:
        return None, "N/A", "N/A", 0

    get_stat = lambda s: getattr(s, stat_col, 0) or 0
    recent_values = [get_stat(s) for s in recent_games_stats]
    recent_avg = round(statistics.mean(recent_values), 2) if recent_values else 0.0

    opp_values = [get_stat(s) for s in opponent_games_stats]
    vs_opponent_avg = round(statistics.mean(opp_values), 2) if opp_values else "N/A"

    if isinstance(vs_opponent_avg, (int, float)) and vs_opponent_avg > 0:
        projected = (recent_avg * 0.6) + (vs_opponent_avg * 0.4)
    else:
        projected = recent_avg
        
    return projected, recent_avg, vs_opponent_avg, len(recent_values) + len(opp_values)


def get_team_projection(db: Session, team_id: int, opponent_team_id: int, prop_type: str):
    """Calculates a projection for a given team and prop type."""
    
    stat_col = VALID_TEAM_STATS.get(prop_type)
    if not stat_col:
        return {"error": f"Invalid prop_type '{prop_type}'. Use one of: {', '.join(VALID_TEAM_STATS)}"}

    # --- Special Case: SPREAD ---
    if prop_type == "SPREAD":
        team_proj, _, _, _ = _calculate_single_team_projection(db, team_id, opponent_team_id, 'points')
        opp_proj, _, _, _ = _calculate_single_team_projection(db, opponent_team_id, team_id, 'points')

        if team_proj is None or opp_proj is None:
            return {"error": "Not enough data to calculate spread."}
            
        projected_spread = team_proj - opp_proj
        
        return {
            "projected_stat": round(projected_spread, 2),
            "upper_bound": round(projected_spread + 5, 2), # Placeholder bounds for spread
            "lower_bound": round(projected_spread - 5, 2),
            "analysis": {
                "recent_avg": "N/A",
                "vs_opponent_avg": "N/A",
                "team_projected_score": round(team_proj, 2),
                "opponent_projected_score": round(opp_proj, 2),
                "games_in_pool": 0,
            },
        }

    # --- Special Case: COMBINED_SCORE ---
    if prop_type == "COMBINED_SCORE":
        recent_games = (
            db.query(Game)
            .filter(or_(Game.home_team_id == team_id, Game.away_team_id == team_id))
            .order_by(desc(Game.game_date))
            .limit(10)
            .all()
        )
        vs_opp_games = (
            db.query(Game)
            .filter(
                or_(
                    (Game.home_team_id == team_id) & (Game.away_team_id == opponent_team_id),
                    (Game.home_team_id == opponent_team_id) & (Game.away_team_id == team_id),
                )
            )
            .order_by(desc(Game.game_date))
            .limit(4)
            .all()
        )
        if not recent_games:
            return {"error": f"No recent game data found for team ID {team_id}."}

        get_total = lambda g: (g.home_team_score or 0) + (g.away_team_score or 0)
        recent_totals = [get_total(g) for g in recent_games]
        recent_avg = round(statistics.mean(recent_totals), 2)
        
        opp_totals = [get_total(g) for g in vs_opp_games]
        vs_opponent_avg = round(statistics.mean(opp_totals), 2) if opp_totals else "N/A"

        projected = (recent_avg * 0.6) + (vs_opponent_avg * 0.4) if isinstance(vs_opponent_avg, (int, float)) else recent_avg
        
        return {
            "projected_stat": round(projected, 2),
            "upper_bound": round(projected + 10, 2),
            "lower_bound": round(projected - 10, 2),
            "analysis": {"recent_avg": recent_avg, "vs_opponent_avg": vs_opponent_avg, "games_in_pool": len(recent_totals) + len(opp_totals)},
        }

    # --- Default Case for other stats (POINTS, REB, AST) ---
    projected, recent_avg, vs_opponent_avg, games_in_pool = _calculate_single_team_projection(db, team_id, opponent_team_id, stat_col)
    
    if projected is None:
        return {"error": f"No recent game data found for team ID {team_id}."}

    return {
        "projected_stat": round(projected, 2),
        "upper_bound": round(projected * 1.1, 2),
        "lower_bound": round(projected * 0.9, 2),
        "analysis": {"recent_avg": recent_avg, "vs_opponent_avg": vs_opponent_avg, "games_in_pool": games_in_pool},
    }
