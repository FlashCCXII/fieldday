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
        priors: Optional[Dict[int, float]] = None, margin_cap: float = MARGIN_CAP,
        ridge: float = RIDGE, prior_weight: float = PRIOR_SEASON_WEIGHT) -> Optional[Ratings]:
    """Ratings from games strictly before `as_of`, this season and last.
    margin_cap / ridge / prior_weight default to CFB's; other sports pass
    their own (gamelines/sports.py) - a 28-point cap means nothing in hockey."""
    use = [g for g in games if g.date < as_of and g.season in (season, season - 1)]
    if len(use) < MIN_GAMES:
        return None
    priors = priors or {}
    teams = sorted({g.home for g in use} | {g.away for g in use})
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    w = np.array([1.0 if g.season == season else prior_weight for g in use], dtype=float)

    # Normal equations are accumulated directly (A = X'WX, b = X'Wy) rather
    # than building the dense design matrices: each game touches 3 (margin) or
    # 4 (points) columns, so A is built in O(games) with no large arrays. The
    # dense version allocated ~2,800 x 520 floats and leaned on BLAS; on the
    # 512MB production instance that path died (a 502 after ~25s).
    home = np.array([idx[g.home] for g in use])
    away = np.array([idx[g.away] for g in use])
    hfa_col = np.array([0.0 if g.neutral else 1.0 for g in use])
    y = np.clip(np.array([g.home_pts - g.away_pts for g in use], dtype=float),
                -margin_cap, margin_cap)

    # --- margin ratings + HFA ------------------------------------------------
    # Row k: +1 at home, -1 at away, hfa at column n.
    H = n
    A = np.zeros((n + 1, n + 1))
    bvec = np.zeros(n + 1)
    np.add.at(A, (home, home), w)
    np.add.at(A, (away, away), w)
    np.add.at(A, (home, away), -w)
    np.add.at(A, (away, home), -w)
    np.add.at(A, (home, H), w * hfa_col)
    np.add.at(A, (H, home), w * hfa_col)
    np.add.at(A, (away, H), -w * hfa_col)
    np.add.at(A, (H, away), -w * hfa_col)
    A[H, H] += float(np.sum(w * hfa_col * hfa_col))
    np.add.at(bvec, home, w * y)
    np.add.at(bvec, away, -w * y)
    bvec[H] += float(np.sum(w * hfa_col * y))
    prior_vec = np.array([priors.get(t, 0.0) for t in teams] + [0.0])
    penalty = np.full(n + 1, ridge)
    penalty[H] = 0.0                       # HFA itself is not shrunk
    beta = np.linalg.solve(A + np.diag(penalty), bvec + penalty * prior_vec)
    margin = {t: float(beta[idx[t]]) for t in teams}
    hfa = float(beta[H])

    # --- points: offence / defence + HFA -------------------------------------
    # Two rows per game (home scoring, away scoring). Columns: mu (0),
    # offence (1..n), defence (n+1..2n), home half-HFA (2n+1).
    m = 2 * n + 2
    team = np.concatenate([home, away])
    opp = np.concatenate([away, home])
    pts = np.array([g.home_pts for g in use] + [g.away_pts for g in use], dtype=float)
    hs = np.concatenate([hfa_col, -hfa_col]) / 2      # home adds hfa/2, away subtracts
    wp = np.concatenate([w, w])
    off_c, def_c, MU, HP = 1 + team, 1 + n + opp, 0, 2 * n + 1
    Ap = np.zeros((m, m))
    bp_vec = np.zeros(m)
    cols = [(np.full(len(team), MU), np.ones(len(team))), (off_c, np.ones(len(team))),
            (def_c, np.ones(len(team))), (np.full(len(team), HP), hs)]
    for ci, vi in cols:
        for cj, vj in cols:
            np.add.at(Ap, (ci, cj), wp * vi * vj)
        np.add.at(bp_vec, ci, wp * vi * pts)
    pen = np.full(m, ridge)
    pen[MU] = 0.0
    pen[HP] = 0.0
    # FCS priors split between worse offence and worse defence.
    pprior = np.zeros(m)
    for t in teams:
        p = priors.get(t, 0.0)
        pprior[1 + idx[t]] = p / 2
        pprior[1 + n + idx[t]] = -p / 2
    bp = np.linalg.solve(Ap + np.diag(pen), bp_vec + pen * pprior)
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


def priors_from_classification(classification: Dict) -> Dict:
    """FCS teams start at FCS_PRIOR; everyone else - FBS, and every team in a
    league with no classes (NHL, MLB, soccer: classification NULL) - at 0."""
    return {t: (FCS_PRIOR if c and c.lower() != "fbs" else 0.0)
            for t, c in classification.items()}
