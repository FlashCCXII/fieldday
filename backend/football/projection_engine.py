# Core logic for calculating NFL player projections

import statistics
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from football.models import NFLPlayer, NFLGame, NFLPlayerGameStats, NFLTeam
from football.schemas import NFLPlayerProjectionResponse, NFLPlayerAnalysis

# --- Player Valid Stats ---
NFL_VALID_PLAYER_STATS = {
    "PASSING_YARDS": "passing_yards",
    "PASSING_TDS": "passing_tds",
    "INTERCEPTIONS": "interceptions",
    "PASS_ATTEMPTS": "pass_attempts",
    "PASS_COMPLETIONS": "pass_completions",
    "LONGEST_PASS": "longest_pass",
    "RUSHING_YARDS": "rushing_yards",
    "RUSHING_TDS": "rushing_tds",
    "RUSHING_ATTEMPTS": "rushing_attempts",
    "LONGEST_RUSH": "longest_rush",
    "RECEPTIONS": "receptions",
    "RECEIVING_YARDS": "receiving_yards",
    "RECEIVING_TDS": "receiving_tds",
    "LONGEST_RECEPTION": "longest_reception",
    "FUMBLES_LOST": "fumbles_lost",
}


def get_nfl_player_projection(db: Session, player_id: str, opponent_team_id: int, prop_type: str, is_home: bool = True, line: float = None, direction: str = None):
    stat_col = NFL_VALID_PLAYER_STATS.get(prop_type.upper())
    if not stat_col:
        return {"error": f"Invalid prop_type '{prop_type}'."}

    base_query = db.query(NFLPlayerGameStats).filter(NFLPlayerGameStats.player_id == player_id)

    # Recent 10 games
    recent_games = base_query.join(NFLGame).order_by(desc(NFLGame.game_date)).limit(10).all()
    if not recent_games:
        return {"error": f"No recent game data for player {player_id}"}

    # Opponent abbreviation
    opponent_abbr = db.query(NFLTeam.team_abbr).filter(NFLTeam.id == opponent_team_id).scalar()
    if not opponent_abbr:
        return {"error": f"Opponent team {opponent_team_id} not found"}

    # Last 4 vs opponent
    opponent_games = (
        base_query.join(NFLGame)
        .filter(or_(NFLGame.home_team_abbr == opponent_abbr, NFLGame.away_team_abbr == opponent_abbr))
        .order_by(desc(NFLGame.game_date))
        .limit(4)
        .all()
    )

    get_stat = lambda s: getattr(s, stat_col, 0) or 0

    recent_values = [get_stat(s) for s in recent_games]
    opp_values = [get_stat(s) for s in opponent_games]
    
    # Get player's team abbreviation to determine home/away
    player_team_abbr = db.query(NFLPlayer.team_abbr).filter(NFLPlayer.id == player_id).scalar()
    
    # Filter home/away from recent games by checking game home/away team
    home_values = [get_stat(s) for s in recent_games if s.game.home_team_abbr == player_team_abbr]
    away_values = [get_stat(s) for s in recent_games if s.game.away_team_abbr == player_team_abbr]

    recent_avg = round(statistics.mean(recent_values), 1) if recent_values else 0.0
    vs_opponent_avg = round(statistics.mean(opp_values), 1) if opp_values else "N/A"
    home_avg = round(statistics.mean(home_values), 1) if home_values else 0.0
    away_avg = round(statistics.mean(away_values), 1) if away_values else 0.0

    # Use home/away average based on is_home parameter
    home_away_avg = home_avg if is_home else away_avg
    
    # Weighted projection: recent (40%) + vs opponent (30%) + home/away (30%)
    if isinstance(vs_opponent_avg, (int, float)):
        projected = (recent_avg * 0.4 + vs_opponent_avg * 0.3 + home_away_avg * 0.3)
    else:
        projected = (recent_avg * 0.7 + home_away_avg * 0.3)
    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    lower, upper = max(0, projected - stdev), projected + stdev

    # Calculate likelihood if line and direction are provided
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

    return NFLPlayerProjectionResponse(
        projected_stat=round(projected, 1),
        upper_bound=round(upper, 1),
        lower_bound=round(lower, 1),
        likelihood=likelihood,
        analysis=NFLPlayerAnalysis(
            recent_avg=recent_avg,
            vs_opponent_avg=vs_opponent_avg,
            home_avg=home_avg,
            away_avg=away_avg,
            games_in_pool=len(recent_values) + len(opp_values),
        ),
    )
