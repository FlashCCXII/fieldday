"""
Opponent-adjusted team ratings for game lines (CFB first).

Why not the NFL engine's recent-points averages: in college football the
schedule dominates. A 56-3 win over an FCS school and a 24-21 loss to a top-10
team say opposite things about the same team, and raw averages read them
backwards. Here every game is explained by BOTH teams' ratings, so a result is
credited relative to who it came against.

Two ridge regressions, walk-forward (only games before `as_of`):

  margin:   home_pts - away_pts  ~  r_home - r_away + HFA * (not neutral)
  points:   team_pts             ~  mu + off_team + def_opp + HFA_pts * (home)

Ridge (not plain least squares) because early in a season most teams have
played three games against three opponents, and unregularised ratings would
chase those few results. The penalty pulls each rating toward a PRIOR:
0 for FBS, FCS_PRIOR for FCS (they are, as a group, far weaker - leaving them
at 0 would make every FBS team that beat one look better than it is).

Last season's games are included at PRIOR_SEASON_WEIGHT. That's the
preseason prior: in week 1 a team's rating is mostly last year, fading as
this year's games accumulate. Margins are capped at MARGIN_CAP so a 70-0
blowout of an FCS school doesn't dominate.

Parameters are set in advance, NOT fitted - so the backtest against CFBD's
closing lines (analysis/backtest_game_lines.py --league cfb) is a genuine
test rather than a fit to its own answer.
"""

from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional

import numpy as np

MARGIN_CAP = 28.0
RIDGE = 3.0
# Tested 22 Sept 2026 (backtest --prior-weight, 600 games): 0.35 / 0.2 / 0.1
# gave spread MAE 14.52 / 14.58 / 14.65 and total MAE 12.81 / 12.74 / 12.76 -
# differences well inside the noise. The data can't tell them apart, so the
# pre-set value stays.
PRIOR_SEASON_WEIGHT = 0.35
FCS_PRIOR = -18.0         # margin rating prior for FCS teams, points
MIN_GAMES = 20            # below this the fit isn't attempted


@dataclass
class GameResult:
    date: date
    season: int
    home: int
    away: int
    home_pts: float
    away_pts: float
    neutral: bool


@dataclass
class Ratings:
    as_of: date
    margin: Dict[int, float]
    hfa: float
    off: Dict[int, float]
    deff: Dict[int, float]
    mu: float
    hfa_pts: float
    n_games: int

    def predict(self, home: int, away: int, neutral: bool = False) -> Optional[dict]:
        if home not in self.margin or away not in self.margin:
            return None
        h = 0.0 if neutral else 1.0
        margin = self.margin[home] - self.margin[away] + self.hfa * h
        home_pts = self.mu + self.off.get(home, 0) + self.deff.get(away, 0) + self.hfa_pts * h / 2
        away_pts = self.mu + self.off.get(away, 0) + self.deff.get(home, 0) - self.hfa_pts * h / 2
        return {"margin": margin, "total": home_pts + away_pts,
                "home_rating": self.margin[home], "away_rating": self.margin[away],
                "hfa": self.hfa * h}


def fit(games: List[GameResult], as_of: date, season: int,
        priors: Optional[Dict[int, float]] = None) -> Optional[Ratings]:
    """Ratings from games strictly before `as_of`, this season and last."""
    use = [g for g in games if g.date < as_of and g.season in (season, season - 1)]
    if len(use) < MIN_GAMES:
        return None
    priors = priors or {}
    teams = sorted({g.home for g in use} | {g.away for g in use})
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    w = np.array([1.0 if g.season == season else PRIOR_SEASON_WEIGHT for g in use])

    # --- margin ratings + HFA ------------------------------------------------
    X = np.zeros((len(use), n + 1))
    y = np.zeros(len(use))
    for k, g in enumerate(use):
        X[k, idx[g.home]] = 1.0
        X[k, idx[g.away]] = -1.0
        X[k, n] = 0.0 if g.neutral else 1.0
        y[k] = float(np.clip(g.home_pts - g.away_pts, -MARGIN_CAP, MARGIN_CAP))
    prior_vec = np.array([priors.get(t, 0.0) for t in teams] + [0.0])
    penalty = np.full(n + 1, RIDGE)
    penalty[n] = 0.0                       # HFA itself is not shrunk
    beta = _ridge(X, y, w, penalty, prior_vec)
    margin = {t: float(beta[idx[t]]) for t in teams}
    hfa = float(beta[n])

    # --- points: offence / defence + HFA -------------------------------------
    rows = []
    for g in use:
        wt = 1.0 if g.season == season else PRIOR_SEASON_WEIGHT
        rows.append((g.home, g.away, g.home_pts, 0.0 if g.neutral else 1.0, wt))
        rows.append((g.away, g.home, g.away_pts, 0.0 if g.neutral else -1.0, wt))
    P = np.zeros((len(rows), 2 * n + 2))
    yp = np.zeros(len(rows))
    wp = np.zeros(len(rows))
    for k, (team, opp, pts, home_sign, wt) in enumerate(rows):
        P[k, 0] = 1.0                      # mu
        P[k, 1 + idx[team]] = 1.0          # offence
        P[k, 1 + n + idx[opp]] = 1.0       # defence (points allowed, + = worse)
        P[k, 1 + 2 * n] = home_sign / 2    # home adds hfa/2, away subtracts
        yp[k] = pts
        wp[k] = wt
    pen = np.full(2 * n + 2, RIDGE)
    pen[0] = 0.0
    pen[1 + 2 * n] = 0.0
    # FCS priors split between worse offence and worse defence.
    pprior = np.zeros(2 * n + 2)
    for t in teams:
        p = priors.get(t, 0.0)
        pprior[1 + idx[t]] = p / 2
        pprior[1 + n + idx[t]] = -p / 2
    bp = _ridge(P, yp, wp, pen, pprior)
    off = {t: float(bp[1 + idx[t]]) for t in teams}
    deff = {t: float(bp[1 + n + idx[t]]) for t in teams}

    return Ratings(as_of=as_of, margin=margin, hfa=hfa, off=off, deff=deff,
                   mu=float(bp[0]), hfa_pts=float(bp[1 + 2 * n]), n_games=len(use))


def _ridge(X, y, w, penalty, prior):
    """argmin sum w (y - Xb)^2 + sum penalty (b - prior)^2."""
    Xw = X * w[:, None]
    A = X.T @ Xw + np.diag(penalty)
    b = Xw.T @ y + penalty * prior
    return np.linalg.solve(A, b)


def priors_from_classification(classification: Dict[int, str]) -> Dict[int, float]:
    return {t: (FCS_PRIOR if (c or "").lower() != "fbs" else 0.0)
            for t, c in classification.items()}
