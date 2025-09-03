# core/projection_engine.py
# This file contains the core logic for calculating player projections.
# This is the final, corrected version with accurate query logic.

import statistics
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc, func, or_

# Import all models to ensure relationships are clear
from basketball.models import Player, Team, Game, PlayerGameStats
from core.models import User, Bet

VALID_STATS = {
    "points": "points",
    "rebounds": "rebounds",
    "assists": "assists",
}

def calculate_game_score(stats: PlayerGameStats) -> float:
    """Calculates the Hollinger Game Score for a single game stat line."""
    if not stats:
        return 0.0
    
    # Use .get() with a default of 0 to handle any missing stats gracefully
    pts = getattr(stats, 'points', 0) or 0
    fgm = getattr(stats, 'field_goals_made', 0) or 0
    fga = getattr(stats, 'field_goals_attempted', 0) or 0
    fta = getattr(stats, 'free_throws_attempted', 0) or 0
    ftm = getattr(stats, 'free_throws_made', 0) or 0
    orb = getattr(stats, 'rebounds_offensive', 0) or 0
    drb = getattr(stats, 'rebounds_defensive', 0) or 0
    stl = getattr(stats, 'steals', 0) or 0
    ast = getattr(stats, 'assists', 0) or 0
    blk = getattr(stats, 'blocks', 0) or 0
    pf = getattr(stats, 'fouls_personal', 0) or 0
    tov = getattr(stats, 'turnovers', 0) or 0

    score = (pts + (0.4 * fgm) - (0.7 * fga) - (0.4 * (fta - ftm)) +
             (0.7 * orb) + (0.3 * drb) + stl + (0.7 * ast) +
             (0.7 * blk) - (0.4 * pf) - tov)
             
    return round(score, 2)

def get_player_projection(db: Session, player_id: int, opponent_team_id: int, prop_type: str):
    """
    Projection = weighted avg of recent form (last 10) and last 4 vs opponent, with simple bounds.
    - Recent 10 = player's last 10 games by game_date (no team restriction)
    - Vs Opponent = player's last 4 games where opponent_team_id was either home or away team
    """
    stat_col = VALID_STATS.get((prop_type or "").lower())
    if not stat_col or not hasattr(PlayerGameStats, stat_col):
        return {"error": f"Invalid prop_type '{prop_type}'. Use one of: {', '.join(VALID_STATS)}"}

    # --- Recent 10 (order by actual game date, then limit) ---
    recent_games_stats = (
    db.query(PlayerGameStats)
    .join(Game, PlayerGameStats.game_id == Game.id)
    .filter(PlayerGameStats.player_id == player_id)
    .filter(PlayerGameStats.minutes_played > 0)  # ✅ exclude DNP/0-min games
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
        .filter(or_(Game.home_team_id == opponent_team_id, Game.away_team_id == opponent_team_id))
        # Optional: same DNP exclusion as above if needed
        # .filter((PlayerGameStats.minutes_played.is_(None)) | (PlayerGameStats.minutes_played > 0))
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

    # --- Weighted projection ---
    if isinstance(vs_opponent_avg, (int, float)) and vs_opponent_avg > 0:
        projected = (recent_avg * 0.6) + (vs_opponent_avg * 0.4)
    else:
        projected = recent_avg

    # --- Bounds from recent-game stdev ---
    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    lower = projected - (stdev * 0.75)
    upper = projected + (stdev * 0.75)

    return {
        "projected_stat": round(projected, 2),
        "upper_bound": round(upper, 2),
        "lower_bound": round(lower, 2),
        "analysis": {
            "recent_avg": recent_avg,
            "vs_opponent_avg": vs_opponent_avg,
            "home_avg": round(statistics.mean([get_stat(s) for s in recent_games_stats if getattr(s, "is_home", None)]), 2) if any(getattr(s, "is_home", None) for s in recent_games_stats) else "N/A",
            "away_avg": round(statistics.mean([get_stat(s) for s in recent_games_stats if getattr(s, "is_home", None) is False]), 2) if any(getattr(s, "is_home", None) is False for s in recent_games_stats) else "N/A",
            "games_in_pool": len(recent_values) + len(opp_values),
        },
    }

