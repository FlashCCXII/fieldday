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
Normal around the market number, with SDs MEASURED as the spread of results
around the book's number (analysis/backtest_game_lines.py, 600 games, 22 Sept
2026): margin 12.68, total 13.46, team points 9.25 (vs the implied team
total). Re-run the backtest each season and update if they drift.

Known simplification: NFL margins cluster on 3 and 7, which a normal ignores,
so a spread of exactly 3 is priced a little too smoothly either side. Fine for
a displayed probability; it would matter for anyone pricing key numbers.
"""

from typing import Optional

from sqlalchemy.orm import Session

from football.models import NFLGame, NFLTeam
from gamelines import pricing

SD_MARGIN, SD_TOTAL, SD_TEAM_POINTS = pricing.SDS["nfl"]
MARKETS = pricing.MARKETS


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


def price(market: str, margin: float, total: float, line=None, direction=None) -> dict:
    """NFL pricing - the league-generic implementation with the NFL's SDs."""
    return pricing.price("nfl", market, margin, total, line, direction)
