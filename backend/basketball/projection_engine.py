# core/projection_engine.py
# This is the final, overhauled version of the player projection engine.
# It fixes data inconsistencies and correctly handles optional betting lines.

import statistics
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

# Import all models to ensure relationships are clear
from basketball.models import Player, Team, Game, PlayerGameStats

VALID_STATS = {
    'pts': 'points',
    'reb': 'rebounds',
    'ast': 'assists',
    'stl': 'steals',
    'blk': 'blocks',
    'fgm': 'field_goals_made',
    'fga': 'field_goals_attempted',
    '3pm': 'three_pointers_made',
    '3pa': 'three_pointers_attempted',
    'tov': 'turnovers',
}

def get_player_projection(db: Session, player_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: float = None, direction: str = None):
    stat_col = VALID_STATS.get((prop_type or "").lower())
    
    if not stat_col:
        return {"error": f"Invalid prop_type '{prop_type}'. Use one of: {', '.join(VALID_STATS.keys())}"}

    base_query = db.query(PlayerGameStats).filter(
        PlayerGameStats.player_id == player_id,
        PlayerGameStats.minutes_played > 0
    )

    recent_games_stats = base_query.join(Game).order_by(desc(Game.game_date)).limit(10).all()
    if not recent_games_stats:
        return {"error": f"No recent game data with minutes played found for player ID {player_id}"}

    opponent_games_stats = (
        db.query(PlayerGameStats)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(
            PlayerGameStats.player_id == player_id,
            PlayerGameStats.minutes_played > 0,
            or_(
                (Game.home_team_id == opponent_team_id),
                (Game.away_team_id == opponent_team_id)
            )
        )
        .order_by(desc(Game.game_date))
        .limit(4)
        .all()
    )

    home_stats = [s for s in recent_games_stats if s.is_home]
    away_stats = [s for s in recent_games_stats if not s.is_home]

    get_stat = lambda s: getattr(s, stat_col, 0) or 0
    recent_values = [get_stat(s) for s in recent_games_stats]
    recent_avg = round(statistics.mean(recent_values), 1) if recent_values else 0.0
    
    opp_values = [get_stat(s) for s in opponent_games_stats]
    vs_opponent_avg = round(statistics.mean(opp_values), 1) if opp_values else "N/A"
    
    home_avg = round(statistics.mean([get_stat(s) for s in home_stats]), 1) if home_stats else 0.0
    away_avg = round(statistics.mean([get_stat(s) for s in away_stats]), 1) if away_stats else 0.0

    weights = {'recent': 0.55, 'opponent': 0.25, 'location': 0.20}
    projected = recent_avg * weights['recent']
    projected += (vs_opponent_avg if isinstance(vs_opponent_avg, (int, float)) else recent_avg) * weights['opponent']
    projected += (home_avg if is_home else away_avg) * weights['location']

    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    lower = max(0, projected - stdev)
    upper = projected + stdev
    
    likelihood = None
    if line is not None and direction is not None:
        total_games = len(recent_values)
        if total_games > 0:
            if direction == 'OVER':
                hit_count = sum(1 for v in recent_values if v > line)
            else:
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
            "games_in_pool": len(recent_values) + len(opp_values),
        },
    }

