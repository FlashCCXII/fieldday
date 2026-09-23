"""
NFL game lines (spread, total, moneyline, team points), anchored on the
posted market line.

Why
---
analysis/backtest_game_lines.py, 600 games walk-forward (22 Sept 2026):

                    MAE model   MAE book   (actual-book) on (model-book)
    spread (margin)    10.86      10.01      slope -0.02 ± 0.20
    total              11.52      10.57      slope -0.08 ± 0.23

The book is more accurate, and the model's disagreement with it carries no
information (slope ~ 0): following it covers ~50%, under the 52.4% needed at
-110. So where a line is posted - nflverse carries one for every scheduled
game - the market number IS the projection. The model's own figure is still
returned as `model_estimate`, labelled as such, and is used alone only when
no line exists.

Distribution
------------
Normal around the market number. Provisional SDs derived from the same
backtest's book MAE (for a normal, sd = MAE * sqrt(pi/2) = 1.2533 * MAE):
margin 10.01 -> 12.5, total 10.57 -> 13.2. The backtest now prints the
measured residual SDs directly; replace these with those numbers.

Known simplification: NFL margins cluster on 3 and 7, which a normal ignores,
so a spread of exactly 3 is priced a little too smoothly either side. Fine for
a displayed probability; it would matter for anyone pricing key numbers.
"""

from statistics import NormalDist
from typing import Optional

from sqlalchemy.orm import Session

from core.projection_math import as_likelihood, probability_ladder
from football.models import NFLGame, NFLTeam

SD_MARGIN = 12.5
SD_TOTAL = 13.2
# A team's points = (total + margin) / 2. With total and margin residuals
# roughly uncorrelated, sd = sqrt(13.2^2 + 12.5^2) / 2 ~ 9.1. Derived, not
# measured - the backtest prints the measured one.
SD_TEAM_POINTS = 9.1

MARKETS = ("SPREAD", "COMBINED_SCORE", "MONEYLINE", "TEAM_POINTS")


def market_for(db: Session, team_id: int, opponent_team_id: int, is_home: bool,
               as_of=None) -> Optional[dict]:
    """
    The posted lines for this fixture, from the TEAM's point of view, or None.

    nflverse's spread_line is the HOME side's expected margin (positive = home
    favoured), so the team's margin is +spread at home and -spread away.
    """
    abbr = dict(db.query(NFLTeam.id, NFLTeam.team_abbr)
                .filter(NFLTeam.id.in_([team_id, opponent_team_id])).all())
    team, opp = abbr.get(team_id), abbr.get(opponent_team_id)
    if not team or not opp:
        return None
    home, away = (team, opp) if is_home else (opp, team)
    q = db.query(NFLGame).filter(
        NFLGame.home_team_abbr == home, NFLGame.away_team_abbr == away,
        NFLGame.spread_line.isnot(None), NFLGame.total_line.isnot(None),
    )
    if as_of is not None:
        game = q.filter(NFLGame.game_date == as_of).first()
    else:
        game = q.filter(NFLGame.home_score.is_(None)).order_by(NFLGame.game_date).first()
    if game is None or not game.total_line or game.total_line <= 0:
        return None
    margin = float(game.spread_line) if is_home else -float(game.spread_line)
    total = float(game.total_line)
    return {
        "game_id": game.id,
        "margin": margin,
        "total": total,
        "team_points": total / 2 + margin / 2,
        "opponent_points": total / 2 - margin / 2,
    }


def _normal_likelihood(mean, sd, line, direction):
    p_over = 1 - NormalDist(mean, sd).cdf(float(line))
    return as_likelihood(p_over if str(direction).upper() == "OVER" else 1 - p_over)


def price(market: str, margin: float, total: float, line=None, direction=None) -> dict:
    """
    Mean, sd, ladder and likelihood for one game market, given the expected
    margin and total (from the market, or the model when there's no line).
    """
    market = market.upper()
    if market == "SPREAD":
        mean, sd = margin, SD_MARGIN
    elif market == "COMBINED_SCORE":
        mean, sd = total, SD_TOTAL
    elif market == "TEAM_POINTS":
        mean, sd = total / 2 + margin / 2, SD_TEAM_POINTS
    elif market == "MONEYLINE":
        # "Did this team win" - direction is ignored at settlement
        # (core/bet_resolution._moneyline_verdict), so it's ignored here too.
        p_win = 1 - NormalDist(margin, SD_MARGIN).cdf(0.0)
        return {"mean": margin, "sd": SD_MARGIN, "ladder": None,
                "likelihood": as_likelihood(p_win), "p_win": p_win}
    else:
        raise ValueError(market)

    ladder = probability_ladder(mean, sd, skewed=False, min_line=None if market == "SPREAD" else 0.5)
    likelihood = (_normal_likelihood(mean, sd, line, direction)
                  if line is not None and direction is not None else None)
    return {"mean": mean, "sd": sd, "ladder": ladder, "likelihood": likelihood}
