# Core logic for calculating NFL team projections

import statistics
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from football.models import NFLTeam, NFLGame, NFLTeamGameStats
from football.schemas import NFLTeamProjectionResponse, NFLTeamAnalysis
from core import defense
from core.projection_math import defense_factor

# Opponent-defence adjustment.
#
# The existing "vs opponent" term here is this team's own last four meetings
# with that franchise, weighted at a flat 30%. In the NFL those four games can
# span five years, so it is mostly a stale signal carrying a large weight. This
# adds what was actually missing: how the opponent has been performing lately,
# against everyone.
#
# NFL_TEAM_DEFENSE_COLUMN inverts for defensive markets - projecting points a
# team ALLOWS is adjusted by the opponent's offence, not their defence.
DEFENSE_GAMES = 6
K_DEFENSE = 4.0
# PROVISIONAL - pending `--defense-sweep`.
W_DEFENSE = 0.50
DEFENSE_CLIP = (0.80, 1.25)


def _team_defense_multiplier(db: Session, opponent_team_id: int, stat_col: str) -> float:
    column = defense.NFL_TEAM_DEFENSE_COLUMN.get(stat_col)
    if column is None:
        return 1.0
    return defense_factor(
        defense.nfl_allowed(db, opponent_team_id, column, DEFENSE_GAMES),
        defense.nfl_league_average(db, column),
        k=K_DEFENSE, weight=W_DEFENSE, clip=DEFENSE_CLIP,
    )

def get_nfl_team_projection_points_only(db: Session, team_id: int, opponent_team_id: int, is_home: bool = True):
    """Helper function to get team points projection without recursion for betting props"""
    base_query = db.query(NFLTeamGameStats).filter(NFLTeamGameStats.team_id == team_id)

    recent_games = base_query.join(NFLGame).order_by(desc(NFLGame.game_date)).limit(10).all()
    if not recent_games:
        return NFLTeamProjectionResponse(
            projected_stat=0.0,
            upper_bound=0.0,
            lower_bound=0.0,
            analysis=NFLTeamAnalysis(
                recent_avg=0.0,
                vs_opponent_avg="N/A",
                home_avg=0.0,
                away_avg=0.0,
                games_in_pool=0,
                team_projected_score=None,
                opponent_projected_score=None,
                winner_name=None,
            ),
        )

    opponent_abbr = db.query(NFLTeam.team_abbr).filter(NFLTeam.id == opponent_team_id).scalar()
    if not opponent_abbr:
        return NFLTeamProjectionResponse(
            projected_stat=0.0,
            upper_bound=0.0,
            lower_bound=0.0,
            analysis=NFLTeamAnalysis(
                recent_avg=0.0,
                vs_opponent_avg="N/A",
                home_avg=0.0,
                away_avg=0.0,
                games_in_pool=0,
                team_projected_score=None,
                opponent_projected_score=None,
                winner_name=None,
            ),
        )

    opponent_games = (
        base_query.join(NFLGame)
        .filter(or_(NFLGame.home_team_abbr == opponent_abbr, NFLGame.away_team_abbr == opponent_abbr))
        .order_by(desc(NFLGame.game_date))
        .limit(4)
        .all()
    )

    get_stat = lambda s: getattr(s, "points_for", 0) or 0

    recent_values = [get_stat(s) for s in recent_games]
    opp_values = [get_stat(s) for s in opponent_games]
    
    # Get team abbreviation to determine home/away
    team_abbr = db.query(NFLTeam.team_abbr).filter(NFLTeam.id == team_id).scalar()
    
    # Filter home/away from recent games by checking game home/away team
    home_values = [get_stat(s) for s in recent_games if s.game.home_team_abbr == team_abbr]
    away_values = [get_stat(s) for s in recent_games if s.game.away_team_abbr == team_abbr]

    recent_avg = round(statistics.mean(recent_values), 1) if recent_values else 0.0
    vs_opponent_avg = round(statistics.mean(opp_values), 1) if opp_values else "N/A"
    # Fall back to recent_avg, not 0.0 - an empty home/away split previously
    # multiplied 0.0 by the 30% location weight, deflating the projection.
    home_avg = round(statistics.mean(home_values), 1) if home_values else recent_avg
    away_avg = round(statistics.mean(away_values), 1) if away_values else recent_avg

    # Use home/away average based on is_home parameter
    home_away_avg = home_avg if is_home else away_avg
    
    # Weighted projection: recent (40%) + vs opponent (30%) + home/away (30%)
    if isinstance(vs_opponent_avg, (int, float)):
        projected = (recent_avg * 0.4 + vs_opponent_avg * 0.3 + home_away_avg * 0.3)
    else:
        projected = (recent_avg * 0.7 + home_away_avg * 0.3)

    # Scale for how the opponent has actually been playing lately. Applied last
    # and multiplicatively so it scales the level rather than shifting it.
    projected = max(0.0, projected * _team_defense_multiplier(db, opponent_team_id, "points_for"))

    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    lower, upper = max(0, projected - stdev), projected + stdev

    return NFLTeamProjectionResponse(
        projected_stat=round(projected, 1),
        upper_bound=round(upper, 1),
        lower_bound=round(lower, 1),
        analysis=NFLTeamAnalysis(
            recent_avg=recent_avg,
            vs_opponent_avg=vs_opponent_avg,
            home_avg=home_avg,
            away_avg=away_avg,
            games_in_pool=len(recent_values) + len(opp_values),
            team_projected_score=projected,
            opponent_projected_score=None,
            winner_name=None,
        ),
    )

# --- Team Valid Stats ---
NFL_VALID_TEAM_STATS = {
    "TEAM_POINTS": "points_for",
    "TOTAL_YARDS": "total_yards",
    "PASSING_YARDS": "passing_yards",
    "RUSHING_YARDS": "rushing_yards",
    "POINTS_AGAINST": "points_against",
    "YARDS_ALLOWED": "yards_allowed",
    "PASSING_YARDS_ALLOWED": "passing_yards_allowed",
    "RUSHING_YARDS_ALLOWED": "rushing_yards_allowed",
    "SACKS": "sacks",
    "INTERCEPTIONS_FORCED": "interceptions_forced",
    "COMBINED_SCORE": None,
    "SPREAD": None,
    "MONEYLINE": None,
}


def get_nfl_team_projection(db: Session, team_id: int, opponent_team_id: int, prop_type: str, is_home: bool = True, line: float = None, direction: str = None):
    stat_col = NFL_VALID_TEAM_STATS.get(prop_type.upper())
    if not (stat_col or prop_type.upper() in ["COMBINED_SCORE", "SPREAD", "MONEYLINE"]):
        return {"error": f"Invalid prop_type '{prop_type}'."}

    # Handle special cases that don't have database columns
    if prop_type.upper() in ["COMBINED_SCORE", "SPREAD", "MONEYLINE"]:
        # Get team and opponent projected scores for betting props (avoid recursion)
        team_points_proj = get_nfl_team_projection_points_only(db, team_id, opponent_team_id, is_home)
        opponent_points_proj = get_nfl_team_projection_points_only(db, opponent_team_id, team_id, not is_home)
        
        team_score = team_points_proj.projected_stat if hasattr(team_points_proj, 'projected_stat') else 0
        opponent_score = opponent_points_proj.projected_stat if hasattr(opponent_points_proj, 'projected_stat') else 0
        
        if prop_type.upper() == "COMBINED_SCORE":
            projected_stat = team_score + opponent_score
        elif prop_type.upper() == "SPREAD":
            projected_stat = team_score - opponent_score
        elif prop_type.upper() == "MONEYLINE":
            # Return team name for winner
            team_name = db.query(NFLTeam.team_name).filter(NFLTeam.id == team_id).scalar()
            opponent_name = db.query(NFLTeam.team_name).filter(NFLTeam.id == opponent_team_id).scalar()
            winner_name = team_name if team_score > opponent_score else opponent_name
            return NFLTeamProjectionResponse(
                projected_stat=0.0,
                upper_bound=0.0,
                lower_bound=0.0,
                analysis=NFLTeamAnalysis(
                    recent_avg=0.0,
                    vs_opponent_avg="N/A",
                    home_avg=0.0,
                    away_avg=0.0,
                    games_in_pool=0,
                    team_projected_score=team_score,
                    opponent_projected_score=opponent_score,
                    winner_name=winner_name,
                ),
            )
        
        return NFLTeamProjectionResponse(
            projected_stat=round(projected_stat, 1),
            upper_bound=round(projected_stat + 5, 1),  # Simple range
            lower_bound=round(projected_stat - 5, 1),
            analysis=NFLTeamAnalysis(
                recent_avg=0.0,
                vs_opponent_avg="N/A",
                home_avg=0.0,
                away_avg=0.0,
                games_in_pool=0,
                team_projected_score=team_score,
                opponent_projected_score=opponent_score,
                winner_name=None,
            ),
        )

    base_query = db.query(NFLTeamGameStats).filter(NFLTeamGameStats.team_id == team_id)

    recent_games = base_query.join(NFLGame).order_by(desc(NFLGame.game_date)).limit(10).all()
    if not recent_games:
        return {"error": f"No recent game data for team {team_id}"}

    opponent_abbr = db.query(NFLTeam.team_abbr).filter(NFLTeam.id == opponent_team_id).scalar()
    if not opponent_abbr:
        return {"error": f"Opponent team {opponent_team_id} not found"}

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
    
    # Get team abbreviation to determine home/away
    team_abbr = db.query(NFLTeam.team_abbr).filter(NFLTeam.id == team_id).scalar()
    
    # Filter home/away from recent games by checking game home/away team
    home_values = [get_stat(s) for s in recent_games if s.game.home_team_abbr == team_abbr]
    away_values = [get_stat(s) for s in recent_games if s.game.away_team_abbr == team_abbr]

    recent_avg = round(statistics.mean(recent_values), 1) if recent_values else 0.0
    vs_opponent_avg = round(statistics.mean(opp_values), 1) if opp_values else "N/A"
    # Fall back to recent_avg, not 0.0 - an empty home/away split previously
    # multiplied 0.0 by the 30% location weight, deflating the projection.
    home_avg = round(statistics.mean(home_values), 1) if home_values else recent_avg
    away_avg = round(statistics.mean(away_values), 1) if away_values else recent_avg

    # Use home/away average based on is_home parameter
    home_away_avg = home_avg if is_home else away_avg
    
    # Weighted projection: recent (40%) + vs opponent (30%) + home/away (30%)
    if isinstance(vs_opponent_avg, (int, float)):
        projected = (recent_avg * 0.4 + vs_opponent_avg * 0.3 + home_away_avg * 0.3)
    else:
        projected = (recent_avg * 0.7 + home_away_avg * 0.3)

    # Scale for how the opponent has actually been playing lately. Applied last
    # and multiplicatively so it scales the level rather than shifting it.
    projected = max(0.0, projected * _team_defense_multiplier(db, opponent_team_id, stat_col))

    stdev = statistics.stdev(recent_values) if len(recent_values) > 1 else 0
    lower, upper = max(0, projected - stdev), projected + stdev

    # Get opponent projected score for team points
    opponent_projected_score = None
    if prop_type.upper() == "TEAM_POINTS":
        try:
            opponent_points_proj = get_nfl_team_projection(db, opponent_team_id, team_id, "TEAM_POINTS", not is_home)
            if hasattr(opponent_points_proj, 'projected_stat'):
                opponent_projected_score = opponent_points_proj.projected_stat
        except:
            pass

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

    return NFLTeamProjectionResponse(
        projected_stat=round(projected, 1),
        upper_bound=round(upper, 1),
        lower_bound=round(lower, 1),
        likelihood=likelihood,
        analysis=NFLTeamAnalysis(
            recent_avg=recent_avg,
            vs_opponent_avg=vs_opponent_avg,
            home_avg=home_avg,
            away_avg=away_avg,
            games_in_pool=len(recent_values) + len(opp_values),
            team_projected_score=projected if prop_type.upper() == "TEAM_POINTS" else None,
            opponent_projected_score=opponent_projected_score,
            winner_name=None,
        ),
    )
