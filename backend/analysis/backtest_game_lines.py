#!/usr/bin/env python3
"""
Walk-forward backtest for GAME LINES (spread, total), scored against the
book's closing line.

Why this exists: every other backtest here is player props. The app has shown
NFL and NBA spreads, totals and moneylines since launch, and nothing has ever
measured them - and three of the three planned sports (CFB, EPL/UCL, MLB)
start with game lines. See docs/EXPANSION-2026-09.md, section 2.

For each completed game with a posted line, both teams are projected using
ONLY games before that date (`as_of`), then compared three ways:

  1. Accuracy     margin / total MAE, model vs book, paired bootstrap.
  2. Information  does the model know anything the line doesn't? Regress
                  (actual - book) on (model - book). A slope indistinguishable
                  from 0 means: whatever the model says beyond the line is
                  noise, and following it can't win.
  3. Betting      when the model disagrees with the book by >= N points, how
                  often does the model's side cover? Break-even at -110 is
                  52.4%. Reported with its standard error, because 55% on 80
                  games is a coin flip.

Expect the honest answer to be "the book is better". Closing lines on game
markets are the most efficient prices in sports betting. That doesn't make
the fair line useless as a display - but the app mustn't imply an edge this
can't show.

Usage
-----
  python analysis/backtest_game_lines.py --league nfl
  python analysis/backtest_game_lines.py --league nfl --games 800 --seed 1
"""

import argparse
import math
import os
import random
import statistics
import sys
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BREAK_EVEN_110 = 110 / 210          # 52.38%: win rate needed at -110 juice
MIN_PRIOR_GAMES = 6
BOOTSTRAP = 2000


@dataclass
class GameLine:
    """One scored game with the book's line and the model's projection."""
    date: object
    label: str
    book_margin: float      # home expected margin, positive = home favoured
    book_total: float
    model_margin: float
    model_total: float
    actual_margin: float
    actual_total: float


# --- Loaders: one per league. A new league registers here. --------------------

def load_nfl(db, limit: int, seed: int) -> List[GameLine]:
    from sqlalchemy import func
    from football.models import NFLGame, NFLTeam, NFLTeamGameStats
    from football.team_projection_engine import get_nfl_team_projection_points_only

    team_id = dict(db.query(NFLTeam.team_abbr, NFLTeam.id).all())
    games = (
        db.query(NFLGame)
        .filter(NFLGame.home_score.isnot(None), NFLGame.away_score.isnot(None),
                NFLGame.spread_line.isnot(None), NFLGame.total_line.isnot(None))
        .order_by(NFLGame.game_date)
        .all()
    )
    rng = random.Random(seed)
    rng.shuffle(games)

    def prior_games(tid, as_of):
        from football.models import NFLGame as G
        return (db.query(func.count(NFLTeamGameStats.id))
                .join(G, NFLTeamGameStats.game_id == G.id)
                .filter(NFLTeamGameStats.team_id == tid, G.game_date < as_of)
                .scalar())

    out: List[GameLine] = []
    for g in games:
        if len(out) >= limit:
            break
        home, away = team_id.get(g.home_team_abbr), team_id.get(g.away_team_abbr)
        if home is None or away is None:
            continue
        if min(prior_games(home, g.game_date), prior_games(away, g.game_date)) < MIN_PRIOR_GAMES:
            continue
        h = get_nfl_team_projection_points_only(db, home, away, True, as_of=g.game_date)
        a = get_nfl_team_projection_points_only(db, away, home, False, as_of=g.game_date)
        hp, ap = h.projected_stat, a.projected_stat
        out.append(GameLine(
            date=g.game_date, label=f"{g.away_team_abbr}@{g.home_team_abbr} {g.game_date}",
            book_margin=float(g.spread_line), book_total=float(g.total_line),
            model_margin=hp - ap, model_total=hp + ap,
            actual_margin=float(g.home_score - g.away_score),
            actual_total=float(g.home_score + g.away_score),
        ))
    return out


def load_cfb(db, limit: int, seed: int) -> List[GameLine]:
    """
    FBS games with a CFBD closing line, each rated from games before its date
    (gamelines/ratings.py). The first seeded season has no prior season to
    lean on, so it's scored only from its own games - and early weeks with
    too few games are skipped rather than guessed.
    """
    from gamelines import data as gl_data
    from gamelines.models import LeagueGame

    games = (db.query(LeagueGame)
             .filter(LeagueGame.league == "cfb", LeagueGame.home_score.isnot(None),
                     LeagueGame.away_score.isnot(None),
                     LeagueGame.market_home_margin.isnot(None),
                     LeagueGame.market_total.isnot(None))
             .all())
    first_season = min((g.season for g in games), default=None)
    games = [g for g in games if g.season != first_season]   # needs a prior season
    random.Random(seed).shuffle(games)

    out: List[GameLine] = []
    for g in games:
        if len(out) >= limit:
            break
        r = gl_data.fitted(db, "cfb", g.game_date, g.season)
        pred = (r.predict(gl_data.team_key(db, "cfb", g.home_team_id), gl_data.team_key(db, "cfb", g.away_team_id),
                          bool(g.neutral_site)) if r else None)
        if pred is None:
            continue
        out.append(GameLine(
            date=g.game_date, label=f"cfb {g.ext_id} {g.game_date}",
            book_margin=float(g.market_home_margin), book_total=float(g.market_total),
            model_margin=pred["margin"], model_total=pred["total"],
            actual_margin=float(g.home_score - g.away_score),
            actual_total=float(g.home_score + g.away_score),
        ))
    return out


LOADERS: Dict[str, Callable] = {"nfl": load_nfl, "cfb": load_cfb}


# --- Metrics (pure; tested in tests/test_game_lines_backtest.py) ---------------

def mae(xs):
    return statistics.mean(abs(x) for x in xs) if xs else float("nan")


def paired_bootstrap(model_err, book_err, n=BOOTSTRAP, seed=0):
    """P(model's MAE is lower than the book's), resampling games."""
    rng = random.Random(seed)
    k = len(model_err)
    wins = 0
    for _ in range(n):
        idx = [rng.randrange(k) for _ in range(k)]
        if sum(abs(model_err[i]) for i in idx) < sum(abs(book_err[i]) for i in idx):
            wins += 1
    return wins / n


def ols_slope(x, y):
    mx, my = statistics.mean(x), statistics.mean(y)
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx == 0:
        return float("nan"), float("nan")
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx
    resid = [b - my - slope * (a - mx) for a, b in zip(x, y)]
    se = math.sqrt(sum(r * r for r in resid) / max(1, len(x) - 2) / sxx)
    return slope, se


def side_record(model, book, actual, threshold):
    """
    Games where |model - book| >= threshold: the model's side (over/home if
    model > book) against the book's number. Pushes (actual == book) dropped.
    Returns (wins, decided).
    """
    wins = decided = 0
    for m, b, a in zip(model, book, actual):
        if abs(m - b) < threshold or a == b:
            continue
        decided += 1
        if (m > b) == (a > b):
            wins += 1
    return wins, decided


def market_residual_sds(lines: List[GameLine]) -> dict:
    """
    How far results land from the BOOK's number - the spreads the app uses
    for its market-anchored probabilities (football/game_lines.py SD_*).
    Team points are measured against the implied total (total/2 +- margin/2).
    """
    margin = [g.actual_margin - g.book_margin for g in lines]
    total = [g.actual_total - g.book_total for g in lines]
    home_pts = [(g.actual_total + g.actual_margin) / 2 - (g.book_total + g.book_margin) / 2 for g in lines]
    away_pts = [(g.actual_total - g.actual_margin) / 2 - (g.book_total - g.book_margin) / 2 for g in lines]
    sd = lambda xs: statistics.pstdev(xs) if len(xs) > 1 else float("nan")  # noqa: E731
    return {"margin": sd(margin), "total": sd(total), "team_points": sd(home_pts + away_pts)}


def report(lines: List[GameLine], out=print):
    n = len(lines)
    out(f"{n} games, walk-forward (each projected from games before its date)\n")
    for market, model, book, actual in (
        ("SPREAD (home margin)", [g.model_margin for g in lines], [g.book_margin for g in lines],
         [g.actual_margin for g in lines]),
        ("TOTAL", [g.model_total for g in lines], [g.book_total for g in lines],
         [g.actual_total for g in lines]),
    ):
        model_err = [a - m for a, m in zip(actual, model)]
        book_err = [a - b for a, b in zip(actual, book)]
        p = paired_bootstrap(model_err, book_err)
        slope, se = ols_slope([m - b for m, b in zip(model, book)],
                              [a - b for a, b in zip(actual, book)])
        out(f"=== {market} ===")
        out(f"  MAE   model {mae(model_err):6.2f}   book {mae(book_err):6.2f}   "
            f"P(model better) = {p:.2f}")
        out(f"  bias  model {statistics.mean(model_err):+6.2f}   book {statistics.mean(book_err):+6.2f}"
            "   (actual - predicted)")
        verdict = ("model adds information beyond the line" if slope - 2 * se > 0
                   else "no information beyond the line (slope CI includes 0)")
        out(f"  (actual - book) on (model - book): slope {slope:+.3f} ± {2 * se:.3f}  -> {verdict}")
        out(f"  model's side vs the book's number (break-even at -110: {BREAK_EVEN_110:.1%})")
        for t in (0.5, 1.5, 3.0, 5.0):
            w, d = side_record(model, book, actual, t)
            if d:
                rate = w / d
                se_r = math.sqrt(rate * (1 - rate) / d)
                flag = "  <- above break-even by >2 SE" if rate - 2 * se_r > BREAK_EVEN_110 else ""
                out(f"    disagree >= {t:>3}:  {w:>4}/{d:<4}  {rate:6.1%}  ± {2 * se_r:4.1%}{flag}")
        out("")

    sds = market_residual_sds(lines)
    out("=== Spread of results around the book's number ===")
    out("  (the SDs football/game_lines.py prices market-anchored probabilities with)")
    out(f"  margin {sds['margin']:.2f}   total {sds['total']:.2f}   team points {sds['team_points']:.2f}")
    out("  (in use: gamelines/pricing.py SDS - update a league's if these drift by >0.5)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--league", default="nfl", choices=sorted(LOADERS))
    parser.add_argument("--games", type=int, default=600)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--prior-weight", type=float, default=None,
                        help="CFB: weight on last season's games (gamelines/ratings.py "
                             "PRIOR_SEASON_WEIGHT, default 0.35). NIL and the portal turn "
                             "rosters over fast - compare e.g. 0.35 vs 0.2 vs 0.1.")
    args = parser.parse_args()
    if args.prior_weight is not None:
        from gamelines import ratings
        ratings.PRIOR_SEASON_WEIGHT = args.prior_weight
        print(f"prior-season weight: {args.prior_weight}")

    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        lines = LOADERS[args.league](db, args.games, args.seed)
    finally:
        db.close()
    if not lines:
        print("No scored games with posted lines found.")
        return 1
    print(f"{args.league.upper()} game lines vs the closing line")
    report(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
