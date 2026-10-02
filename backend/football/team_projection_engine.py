# Core logic for calculating NFL team projections

import statistics
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc, or_

from football.models import NFLTeam, NFLGame, NFLTeamGameStats
from football.schemas import NFLTeamProjectionResponse, NFLTeamAnalysis
from core import defense
from core.projection_math import defense_factor
from football import game_lines
from gamelines import pricing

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


def _team_defense_multiplier(db: Session, opponent_team_id: int, stat_col: str, as_of=None) -> float:
    column = defense.NFL_TEAM_DEFENSE_COLUMN.get(stat_col)
    if column is None:
        return 1.0
    return defense_factor(
        defense.nfl_allowed(db, opponent_team_id, column, DEFENSE_GAMES, as_of=as_of),
        defense.nfl_league_average(db, column, as_of=as_of),
        k=K_DEFENSE, weight=W_DEFENSE, clip=DEFENSE_CLIP,
    )

def get_nfl_team_projection_points_only(db: Session, team_id: int, opponent_team_id: int,
                                        is_home: bool = True, as_of=None):
    """
    Team points projection, without re-entering get_nfl_team_projection.

    Memoised per session. COMBINED_SCORE, SPREAD and MONEYLINE each need both
    teams' scores, and TEAM_POINTS needs the opponent's - so a summary request
    asks for the same four numbers eight times over. The underlying data can't
    change inside one request, so recomputing is pure waste.

    Keyed on the session's identity: a cache that outlived the request would
    serve yesterday's numbers after a seed, and the seeder runs weekly.
    """
    cache = getattr(db, "_points_only_cache", None)
    if cache is None:
        cache = {}
        try:
            db._points_only_cache = cache
        except AttributeError:
            # A session object that won't take attributes - skip caching
            # rather than fail.
            cache = None
    key = (team_id, opponent_team_id, bool(is_home), as_of)
    if cache is not None and key in cache:
        return cache[key]

    result = _compute_nfl_points_only(db, team_id, opponent_team_id, is_home, as_of=as_of)
    if cache is not None:
        cache[key] = result
    return result


def _compute_nfl_points_only(db: Session, team_id: int, opponent_team_id: int, is_home: bool = True,
                             as_of=None):
    # `as_of`: only games strictly before this date - the walk-forward
    # discipline the game-lines backtest needs (analysis/backtest_game_lines.py).
    # None in live use, which is unchanged.
    base_query = db.query(NFLTeamGameStats).join(NFLGame).filter(NFLTeamGameStats.team_id == team_id)
    if as_of is not None:
        base_query = base_query.filter(NFLGame.game_date < as_of)

    # joinedload, because the home/away split below reads `s.game.*` on every
    # row. Without it SQLAlchemy lazy-loads each game one at a time - ten extra
    # round trips per call, on a call the summary endpoint makes repeatedly.
    recent_games = (
        base_query
        .options(joinedload(NFLTeamGameStats.game))
        .order_by(desc(NFLGame.game_date))
        .limit(10)
        .all()
    )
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
        base_query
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
    projected = max(0.0, projected * _team_defense_multiplier(db, opponent_team_id, "points_for", as_of=as_of))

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

def _game_market(db, team_id, opponent_team_id, market, is_home, line, direction):
    """
    Spread, total, moneyline and team points, centred on the market line where
    one is posted. The model's own number rides along as `model_estimate`.
    """
    team = get_nfl_team_projection_points_only(db, team_id, opponent_team_id, is_home)
    opp = get_nfl_team_projection_points_only(db, opponent_team_id, team_id, not is_home)
    model_team = getattr(team, "projected_stat", 0.0) or 0.0
    model_opp = getattr(opp, "projected_stat", 0.0) or 0.0
    model_margin, model_total = model_team - model_opp, model_team + model_opp

    posted = game_lines.market_for(db, team_id, opponent_team_id, is_home)
    has_model = bool(model_team or model_opp)
    if posted and not (pricing.GAME_LINE_CENTRE == "model" and has_model):
        margin, total, source = posted["margin"], posted["total"], "market"
    else:
        margin, total, source = model_margin, model_total, "model"

    priced = game_lines.price(market, margin, total, line, direction)
    mean, sd = priced["mean"], priced["sd"]
    model_value = {"SPREAD": model_margin, "COMBINED_SCORE": model_total,
                   "TEAM_POINTS": model_team, "MONEYLINE": model_margin}[market]
    market_value = None
    if posted:
        market_value = {"SPREAD": posted["margin"], "COMBINED_SCORE": posted["total"],
                        "TEAM_POINTS": posted["team_points"], "MONEYLINE": posted["margin"]}[market]

    team_pts = total / 2 + margin / 2
    opp_pts = total / 2 - margin / 2
    winner_name = None
    if market == "MONEYLINE":
        names = dict(db.query(NFLTeam.id, NFLTeam.team_name)
                     .filter(NFLTeam.id.in_([team_id, opponent_team_id])).all())
        winner_name = names.get(team_id) if margin >= 0 else names.get(opponent_team_id)

    ladder = priced["ladder"]
    # The fair line is where over/under is 50/50. With a posted spread or
    # total that is, by definition, the posted number - use it exactly rather
    # than the nearest half-point rung (a 3.0 spread would otherwise read 2.5).
    fair = ladder["fair_line"] if ladder else None
    if source == "market" and market in ("SPREAD", "COMBINED_SCORE"):
        fair = market_value
    return NFLTeamProjectionResponse(
        # MONEYLINE keeps its old shape (0.0 + winner_name) so the screens
        # that read it are unchanged; the win probability is in `likelihood`.
        projected_stat=round(mean, 1) if market != "MONEYLINE" else 0.0,
        upper_bound=round(mean + sd, 1),
        lower_bound=round(mean - sd, 1) if market == "SPREAD" else round(max(0.0, mean - sd), 1),
        likelihood=priced["likelihood"],
        fair_line=fair,
        ladder=ladder,
        line_source=source,
        market_line=round(market_value, 1) if market_value is not None else None,
        model_estimate=round(model_value, 1),
        analysis=NFLTeamAnalysis(
            recent_avg=getattr(getattr(team, "analysis", None), "recent_avg", None),
            vs_opponent_avg="N/A",
            games_in_pool=getattr(getattr(team, "analysis", None), "games_in_pool", 0),
            team_projected_score=round(team_pts, 1),
            opponent_projected_score=round(opp_pts, 1),
            winner_name=winner_name,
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

    # Game markets: anchored on the posted line (football/game_lines.py).
    if prop_type.upper() in game_lines.MARKETS:
        return _game_market(db, team_id, opponent_team_id, prop_type.upper(), is_home, line, direction)

    base_query = db.query(NFLTeamGameStats).filter(NFLTeamGameStats.team_id == team_id)

    # joinedload, because the home/away split below reads `s.game.*` on every
    # row. Without it SQLAlchemy lazy-loads each game one at a time - ten extra
    # round trips per call, on a call the summary endpoint makes repeatedly.
    recent_games = (
        base_query.join(NFLGame)
        .options(joinedload(NFLTeamGameStats.game))
        .order_by(desc(NFLGame.game_date))
        .limit(10)
        .all()
    )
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

    # Get opponent projected score for team points.
    #
    # Via points_only, NOT by re-entering this function. Calling
    # get_nfl_team_projection(opponent, team, "TEAM_POINTS") made A ask B for
    # its points, which asked A for its points, which asked B... - infinite
    # mutual recursion that only stopped when Python hit its recursion limit
    # around 278 levels down. The bare `except:` below then swallowed the
    # RecursionError, so it never surfaced as anything but slowness.
    #
    # Measured cost: TEAM_POINTS alone issued 3,894 queries out of the 4,123
    # a full team summary took. Against Render's Postgres, at roughly 40ms a
    # round trip, that is about two and a half minutes for one screen.
    #
    # points_only exists precisely for this - the COMBINED_SCORE / SPREAD /
    # MONEYLINE branch above already uses it, with a comment saying "avoid
    # recursion". This path just never got the same treatment.
    opponent_projected_score = None
    if prop_type.upper() == "TEAM_POINTS":
        try:
            opponent_points_proj = get_nfl_team_projection_points_only(
                db, opponent_team_id, team_id, not is_home
            )
            if hasattr(opponent_points_proj, "projected_stat"):
                opponent_projected_score = opponent_points_proj.projected_stat
        except Exception as exc:
            # Narrowed from a bare `except:`, which caught the RecursionError
            # above and turned a hard failure into a silent slow one.
            print(f"  (opponent points projection failed: {type(exc).__name__}: {exc})")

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
