"""
Pricing game markets (spread, total, team points, moneyline) from an expected
margin and total, per league.

Normal around the centre, with each league's measured spread of results
around the market number (analysis/backtest_game_lines.py prints them).

  nfl  measured 22 Sept 2026, 600 games: 12.68 / 13.46 / 9.25
  cfb  measured 22 Sept 2026, 600 games (2024-26): 15.46 / 15.81 / 11.06
"""
import math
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


def _pmf(lam: float, top: int = 25):
    lam = max(lam, 0.02)
    out, term = [], math.exp(-lam)
    for k in range(top + 1):
        if k:
            term *= lam / k
        out.append(term)
    return out


def _poisson_ladder(dist: dict, lines):
    """dist: {value: probability}. Over/under % at each line, like probability_ladder."""
    def p_over(line):
        return sum(p for v, p in dist.items() if v > line)
    probs = [p_over(ln) for ln in lines]
    best = min(range(len(lines)), key=lambda i: (abs(probs[i] - 0.5), lines[i]))
    return {"fair_line": lines[best], "fair_p_over": round(probs[best], 3), "start": lines[0], "step": 1.0,
            "over_pct": [as_likelihood(x)["percentage"] for x in probs],
            "under_pct": [as_likelihood(1 - x)["percentage"] for x in probs]}, p_over


def poisson_price(league: str, market: str, margin: float, total: float, line=None, direction=None) -> dict:
    """
    Hockey and soccer: each side's score ~ Poisson(lambda), lambdas from the
    projected margin and total (team = total/2 + margin/2), independent. The
    joint table gives everything: 1X2 and the draw, puck/handicap lines (the
    margin's distribution), totals, team totals and both-teams-to-score.
    Probabilities are for THIS team (margin is from its side).
    """
    from gamelines import sports
    ties = sports.config(league)["ties"]
    lam_t = max(total / 2 + margin / 2, 0.05)
    lam_o = max(total / 2 - margin / 2, 0.05)
    pt, po = _pmf(lam_t), _pmf(lam_o)
    joint = [(i, j, a * b) for i, a in enumerate(pt) for j, b in enumerate(po)]
    p_win = sum(p for i, j, p in joint if i > j)
    p_draw = sum(p for i, j, p in joint if i == j)
    market = market.upper()

    def yes_no(p):
        # Lineless yes/no markets: OVER = yes. UNDER = no.
        return {"mean": round(100 * p, 1), "sd": 0.0, "ladder": None,
                "likelihood": as_likelihood(p if str(direction or "OVER").upper() == "OVER" else 1 - p), "p_win": p}

    if market == "MONEYLINE":
        # NHL: a regulation tie goes to OT/shootout, called a coin flip.
        # Soccer: a draw is a loss for a "wins in 90" bet.
        p = p_win + (0.5 * p_draw if ties == "ot" else 0.0)
        return {"mean": margin, "sd": (lam_t + lam_o) ** 0.5, "ladder": None,
                "likelihood": as_likelihood(p), "p_win": p}
    if market == "DRAW":
        return yes_no(p_draw)
    if market == "BTTS":
        return yes_no((1 - pt[0]) * (1 - po[0]))
    if market == "SPREAD":
        dist = {}
        for i, j, p in joint:
            dist[i - j] = dist.get(i - j, 0.0) + p
        lines = [x + 0.5 for x in range(-5, 5)]
        mean, sd = margin, (lam_t + lam_o) ** 0.5
    elif market == "COMBINED_SCORE":
        dist = {}
        for i, j, p in joint:
            dist[i + j] = dist.get(i + j, 0.0) + p
        lines = [x + 0.5 for x in range(0, 12)]
        mean, sd = lam_t + lam_o, (lam_t + lam_o) ** 0.5
    elif market == "TEAM_POINTS":
        dist = dict(enumerate(pt))
        lines = [x + 0.5 for x in range(0, 8)]
        mean, sd = lam_t, lam_t ** 0.5
    else:
        raise ValueError(market)
    ladder, p_over = _poisson_ladder(dist, lines)
    likelihood = None
    if line is not None and direction is not None:
        p = p_over(float(line))
        likelihood = as_likelihood(p if str(direction).upper() == "OVER" else 1 - p)
    return {"mean": mean, "sd": sd, "ladder": ladder, "likelihood": likelihood}


def price(league: str, market: str, margin: float, total: float, line=None, direction=None) -> dict:
    from gamelines import sports
    cfg = sports.config(league)
    if cfg["family"] == "poisson":
        return poisson_price(league, market, margin, total, line, direction)
    sd_margin, sd_total, sd_team = SDS.get(league) or cfg.get("sds") or SDS["cfb"]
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
