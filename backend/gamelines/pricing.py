"""
Pricing game markets (spread, total, team points, moneyline) from an expected
margin and total, per league.

Normal around the centre, with each league's measured spread of results
around the market number (analysis/backtest_game_lines.py prints them).

  nfl  measured 22 Sept 2026, 600 games: 12.68 / 13.46 / 9.25
  cfb  measured 22 Sept 2026, 600 games (2024-26): 15.46 / 15.81 / 11.06
"""
from statistics import NormalDist

from core.projection_math import as_likelihood, probability_ladder

# (margin, total, team points)
SDS = {
    "nfl": (12.68, 13.46, 9.25),
    "cfb": (15.46, 15.81, 11.06),
}

MARKETS = ("SPREAD", "COMBINED_SCORE", "MONEYLINE", "TEAM_POINTS")

# Where game-line projections (spread, total, moneyline, team points) are
# CENTRED when a line is posted:
#
#   "model"   our own projected score; the posted line is shown as the line
#             to bet against. (Product decision, Oct 2026: a projection that
#             always equals the posted line tells the user nothing.)
#   "market"  the posted line itself; our number shown beside it.
#
# The trade-off, measured: on NFL (600 games) and CFB (600) the posted line
# was the more accurate number and ours added no information beyond it
# (slope ~0 - football/game_lines.py, docs/EXPANSION-2026-09.md). So with
# "model", win and cover probabilities away from 50% are our view, not an
# edge, and run overconfident on big disagreements. Switch back here if the
# bet-tracking record says so.
GAME_LINE_CENTRE = "model"


def _normal_likelihood(mean, sd, line, direction):
    p_over = 1 - NormalDist(mean, sd).cdf(float(line))
    return as_likelihood(p_over if str(direction).upper() == "OVER" else 1 - p_over)


def price(league: str, market: str, margin: float, total: float, line=None, direction=None) -> dict:
    sd_margin, sd_total, sd_team = SDS[league]
    market = market.upper()
    if market == "SPREAD":
        mean, sd = margin, sd_margin
    elif market == "COMBINED_SCORE":
        mean, sd = total, sd_total
    elif market == "TEAM_POINTS":
        mean, sd = total / 2 + margin / 2, sd_team
    elif market == "MONEYLINE":
        # "Did this team win" - direction is ignored at settlement
        # (core/bet_resolution._moneyline_verdict), so it's ignored here too.
        p_win = 1 - NormalDist(margin, sd_margin).cdf(0.0)
        return {"mean": margin, "sd": sd_margin, "ladder": None,
                "likelihood": as_likelihood(p_win), "p_win": p_win}
    else:
        raise ValueError(market)
    ladder = probability_ladder(mean, sd, skewed=False,
                                min_line=None if market == "SPREAD" else 0.5)
    likelihood = (_normal_likelihood(mean, sd, line, direction)
                  if line is not None and direction is not None else None)
    return {"mean": mean, "sd": sd, "ladder": ladder, "likelihood": likelihood}
