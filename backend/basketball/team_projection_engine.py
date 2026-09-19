# basketball/team_projection_engine.py
#
# Team projections for NBA.
#
# Key modelling change: a team's expected score is now a function of its own
# offense AND the opponent's defense. Previously only the team's own recent
# scoring was used, which meant a high-pace team that scores 118 and concedes
# 122 would be projected to beat a slower team that scores 114 and concedes
# 108 - every time, regardless of how good either team actually is.
# `opponent_points` was collected by the seeder but never read.

import statistics
from statistics import NormalDist

from sqlalchemy.orm import Session
from sqlalchemy import desc, func

from basketball.models import Team, Game, TeamGameStats
from core import defense
from core.projection_math import defense_factor

# Opponent-defence adjustment for the non-scoring team markets. Points already
# had one (see _expected_score); rebounds and assists did not, because
# TeamGameStats has no "rebounds allowed" column. It turns out none was needed:
# the OPPONENT'S ROW in the same game is what the team conceded. core/defense.py
# does that join, which closes a limitation previously documented here as
# unfixable.
DEFENSE_GAMES = 10
K_DEFENSE = 4.0
# PROVISIONAL - pending `--defense-sweep`.
W_DEFENSE = 0.50
DEFENSE_CLIP = (0.85, 1.18)

VALID_STATS = {
    "TEAM_POINTS": "points",
    "TEAM_REB": "rebounds",
    "TEAM_AST": "assists",
    "COMBINED_SCORE": "points",
    "SPREAD": "points",
    "MONEYLINE": "points",
}

RECENT_GAME_COUNT = 10

# Applied in full to the home team. Replaces the previous approach of *both*
# blending home/away scoring levels at 15% and adding a flat +2.0, which
# double-counted location.
HOME_ADVANTAGE = 2.4

# Standard deviation of NBA game margins, used to turn a projected margin into
# a win probability. Roughly stable season to season.
MARGIN_SIGMA = 13.5

DEFAULT_LEAGUE_PPG = 114.0


def _mean(values, fallback=0.0):
    """Mean of `values`, or `fallback` when the sample is empty.

    The old helper returned 0.0 for an empty list, and that 0.0 was then
    multiplied into the weighted projection - silently deflating any
    projection where a home/away split happened to be empty.
    """
    return round(statistics.mean(values), 1) if values else fallback


def _league_average_points(db: Session) -> float:
    avg = db.query(func.avg(TeamGameStats.points)).scalar()
    return float(avg) if avg else DEFAULT_LEAGUE_PPG


def _team_form(db: Session, team_id: int):
    """Recent scoring and scoring-allowed profile for one team."""
    stats = (
        db.query(TeamGameStats)
        .join(Game)
        .filter(TeamGameStats.team_id == team_id)
        .order_by(desc(Game.game_date))
        .limit(RECENT_GAME_COUNT)
        .all()
    )
    if not stats:
        return None

    points_for = [s.points or 0 for s in stats]
    points_against = [s.opponent_points or 0 for s in stats]

    return {
        "stats": stats,
        "points_for": _mean(points_for),
        "points_against": _mean(points_against, fallback=DEFAULT_LEAGUE_PPG),
        "points_for_values": points_for,
    }


def _expected_score(team_form, opponent_form, is_home: bool, league_ppg: float) -> float:
    """
    Expected points for a team against a specific opponent.

    Multiplicative form: own offense scaled by how much the opponent tends to
    concede relative to league average. A team that allows exactly league
    average leaves the projection unchanged; a strong defense pulls it down.
    """
    offense = team_form["points_for"]
    defense_allowed = opponent_form["points_against"]

    if league_ppg > 0 and offense and defense_allowed:
        expected = offense * (defense_allowed / league_ppg)
    else:
        expected = offense

    if is_home:
        expected += HOME_ADVANTAGE
    return expected


def _stat_projection(db: Session, team_id: int, opponent_team_id: int, is_home: bool, stat_col: str):
    """
    Projection for a simple counting stat (points / rebounds / assists).

    All three now get an opponent-defence adjustment. Points go through
    _expected_score, which scales own offence by the opponent's points allowed.
    Rebounds and assists used to get nothing - the comment here said there was
    no 'rebounds allowed' column to adjust against, which was true of the table
    but not of the data: the opponent's own row in each game IS what was
    conceded. core/defense.py reads it.
    """
    form = _team_form(db, team_id)
    if not form:
        return {"error": f"No recent game data for team ID {team_id}"}

    stats = form["stats"]
    values = [getattr(s, stat_col, 0) or 0 for s in stats]
    recent_avg = _mean(values)

    home_values = [getattr(s, stat_col, 0) or 0 for s in stats if s.is_home]
    away_values = [getattr(s, stat_col, 0) or 0 for s in stats if not s.is_home]
    # Fall back to the overall average rather than 0.0 when a split is empty.
    home_avg = _mean(home_values, fallback=recent_avg)
    away_avg = _mean(away_values, fallback=recent_avg)

    if stat_col == "points":
        opponent_form = _team_form(db, opponent_team_id)
        if not opponent_form:
            return {"error": f"No recent game data for opponent team ID {opponent_team_id}"}
        projected = _expected_score(form, opponent_form, is_home, _league_average_points(db))
    else:
        location_avg = home_avg if is_home else away_avg
        projected = recent_avg * 0.85 + location_avg * 0.15
        column = defense.NBA_DEFENSE_COLUMN.get(stat_col)
        if column:
            projected *= defense_factor(
                defense.nba_allowed(db, opponent_team_id, column, DEFENSE_GAMES),
                defense.nba_league_average(db, column),
                k=K_DEFENSE, weight=W_DEFENSE, clip=DEFENSE_CLIP,
            )

    return {
        "projected_stat": round(projected, 1),
        "values": values,
        "recent_avg": recent_avg,
        "home_avg": home_avg,
        "away_avg": away_avg,
    }


def _describe(percentage: int) -> str:
    if percentage >= 80:
        return "Near Guarantee"
    if percentage >= 60:
        return "Likely"
    if percentage >= 40:
        return "Possible"
    return "Unlikely"


def get_team_projection(
    db: Session,
    team_id: int,
    opponent_team_id: int,
    prop_type: str,
    is_home: bool,
    line: float = None,
    direction: str = None,
):
    if prop_type in ("TEAM_POINTS", "TEAM_REB", "TEAM_AST"):
        stat_col = VALID_STATS[prop_type]
        proj = _stat_projection(db, team_id, opponent_team_id, is_home, stat_col)
        if "error" in proj:
            return proj

        values = proj["values"]
        stdev = statistics.stdev(values) if len(values) > 1 else 0

        likelihood = None
        if line is not None and direction is not None and values:
            hits = sum(1 for v in values if v > line) if direction == "OVER" else sum(1 for v in values if v < line)
            percentage = round((hits / len(values)) * 100)
            likelihood = {"percentage": percentage, "text": _describe(percentage)}

        return {
            "projected_stat": proj["projected_stat"],
            "lower_bound": round(max(0, proj["projected_stat"] - stdev), 1),
            "upper_bound": round(proj["projected_stat"] + stdev, 1),
            "likelihood": likelihood,
            # Previously returned {}, so the UI's breakdown rows all rendered
            # as "—" for team props.
            "analysis": {
                "recent_avg": proj["recent_avg"],
                "home_avg": proj["home_avg"],
                "away_avg": proj["away_avg"],
            },
        }

    # --- Game-level props: COMBINED_SCORE / SPREAD / MONEYLINE ---
    team_form = _team_form(db, team_id)
    opponent_form = _team_form(db, opponent_team_id)
    if not team_form or not opponent_form:
        return {"error": "Could not retrieve data for one or both teams."}

    league_ppg = _league_average_points(db)
    team_score = _expected_score(team_form, opponent_form, is_home, league_ppg)
    opponent_score = _expected_score(opponent_form, team_form, not is_home, league_ppg)

    margin = team_score - opponent_score  # positive => this team is favoured
    win_probability = 1 - NormalDist(margin, MARGIN_SIGMA).cdf(0)

    projected, winner_name = 0.0, None
    likelihood = None

    if prop_type == "COMBINED_SCORE":
        projected = team_score + opponent_score
    elif prop_type in ("SPREAD", "MONEYLINE"):
        # MARGIN, not betting-sheet convention: positive means this team is
        # projected to WIN by that much.
        #
        # This used to return -margin, to match the way a sportsbook quotes a
        # favourite as a negative number. That reads correctly on its own and
        # was wrong in two ways here. The NFL engine never did it, so the same
        # prop carried opposite signs in the two sports. And it made OVER /
        # UNDER ambiguous: on a line of -3.5, "OVER" could mean the margin
        # exceeds -3.5, or that the team covers -3.5, which are different bets
        # whenever the sign flips. That ambiguity is why spreads could not be
        # settled automatically at all.
        #
        # As a margin, a spread is just a number like any other stat, and
        # "OVER 3.5" means what it says: win by 4 or more. The UI labels it
        # "margin" so nobody reads it as a book's line.
        projected = margin

        if prop_type == "MONEYLINE":
            winner_name = (
                db.query(Team.full_name)
                .filter(Team.id == (team_id if margin > 0 else opponent_team_id))
                .scalar()
            )
            percentage = round(max(1, min(99, win_probability * 100)))
            likelihood = {"percentage": percentage, "text": _describe(percentage)}

    if prop_type in ("COMBINED_SCORE", "SPREAD") and line is not None and direction is not None:
        # Probability from the projected distribution rather than the previous
        # flat 65/35 guess. Total score is the sum of two team scores, so it
        # carries more variance than a single spread.
        sigma = MARGIN_SIGMA * (1.4 if prop_type == "COMBINED_SCORE" else 1.0)
        p_over = 1 - NormalDist(projected, sigma).cdf(line)
        probability = p_over if direction == "OVER" else 1 - p_over
        percentage = round(max(1, min(99, probability * 100)))
        likelihood = {"percentage": percentage, "text": _describe(percentage)}

    spread_sigma = MARGIN_SIGMA * (1.4 if prop_type == "COMBINED_SCORE" else 1.0)

    return {
        "projected_stat": round(projected, 1),
        "upper_bound": round(projected + spread_sigma, 1),
        "lower_bound": round(projected - spread_sigma, 1),
        "likelihood": likelihood,
        "analysis": {
            "team_projected_score": round(team_score, 1),
            "opponent_projected_score": round(opponent_score, 1),
            "winner_name": winner_name,
        },
    }
