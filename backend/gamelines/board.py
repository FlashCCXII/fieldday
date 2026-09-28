"""
The slate board: what game-lines-only leagues (CFB) show where NFL/NBA show
Top Picks.

Not picks. The CFB backtest (docs/EXPANSION-2026-09.md) found the closing
line beats the ratings model on spreads, and the model's disagreements cover
about half the time - so a ranked list of "picks" would imply an edge the
data says isn't there. A 60-game slate still needs a way in, so this sorts
it by things that are TRUE about the games, read off the posted lines:

  upsets       underdogs with the best chance to win outright
  coin_flips   the closest spreads
  shootouts    the highest totals
  grinders     the lowest totals
  model_gaps   where our model and the line disagree most - labelled with
               what the backtest found, so nobody mistakes it for an edge

Win probabilities come from the same normal model the rest of the app prices
with (gamelines/pricing.py), centred on the market line.
"""
from datetime import date, datetime, timedelta, timezone
from statistics import NormalDist
from typing import List

from sqlalchemy.orm import Session

from core import clock
from gamelines import engine, pricing
from gamelines.models import LeagueGame

PER_SECTION = 5
UPSET_FLOOR = 0.25          # below this an underdog isn't a live upset
COIN_FLIP_SPREAD = 3.5


def _win_prob(league: str, home_margin: float) -> float:
    sd_margin = pricing.SDS[league][0]
    return 1 - NormalDist(home_margin, sd_margin).cdf(0.0)


def board(db: Session, league: str, days: int = 8, today: date = None) -> dict:
    today = today or clock.sports_today()
    now = datetime.now(timezone.utc)
    games = (db.query(LeagueGame)
             .filter(LeagueGame.league == league, LeagueGame.home_score.is_(None),
                     LeagueGame.game_date >= today,
                     LeagueGame.game_date <= today + timedelta(days=days))
             .order_by(LeagueGame.game_date).all())
    teams = engine._teams(db, {g.home_team_id for g in games} | {g.away_team_id for g in games})

    def name(tid):
        return getattr(teams.get(tid), "name", None)

    def item(g, team_id, market, headline, detail, value):
        return {"game": engine.matchup(g, teams), "team_id": team_id, "team_name": name(team_id),
                "side": "home" if team_id == g.home_team_id else "away",
                "market": market, "headline": headline, "detail": detail, "value": value}

    # Games under way are priced off pre-game lines - not what a live bettor
    # needs - so the board drops them at kickoff (they stay on the schedule).
    games = [g for g in games if not (g.start_time and clock.has_started(clock.iso_utc(g.start_time), now))]
    priced = [g for g in games if g.market_home_margin is not None and g.market_total is not None]
    upsets, flips, totals, gaps = [], [], [], []
    for g in priced:
        m, t = g.market_home_margin, g.market_total
        p_home = _win_prob(league, m)
        dog = g.away_team_id if m > 0 else g.home_team_id
        fav = g.home_team_id if m > 0 else g.away_team_id
        p_dog = 1 - p_home if m > 0 else p_home
        if m != 0 and p_dog >= UPSET_FLOOR:
            upsets.append(item(g, dog, "MONEYLINE", f"{round(p_dog * 100)}% to win",
                               f"+{abs(m):g} underdog vs {name(fav)}", p_dog))
        if abs(m) <= COIN_FLIP_SPREAD:
            flips.append(item(g, fav, "SPREAD",
                              "Pick'em" if m == 0 else f"{name(fav)} -{abs(m):g}",
                              f"{round(max(p_home, 1 - p_home) * 100)}% / "
                              f"{round(min(p_home, 1 - p_home) * 100)}% to win", abs(m)))
        totals.append((t, g))
        model = engine._model(db, league, g)
        if model is not None:
            gap = model["margin"] - m                 # + : model likes home more than the line
            side = g.home_team_id if gap > 0 else g.away_team_id
            model_side_margin = model["margin"] if side == g.home_team_id else -model["margin"]
            line_side_margin = m if side == g.home_team_id else -m
            gaps.append(item(g, side, "SPREAD",
                             f"Model {model_side_margin:+.1f} vs line {line_side_margin:+g}",
                             f"our model rates {name(side)} {abs(gap):.1f} pts better than the line does",
                             abs(gap)))

    upsets.sort(key=lambda x: -x["value"])
    flips.sort(key=lambda x: x["value"])
    totals.sort(key=lambda x: -x[0])
    gaps.sort(key=lambda x: -x["value"])

    def total_item(t, g, label):
        return item(g, g.home_team_id, "COMBINED_SCORE", f"O/U {t:g}", label, t)

    return {
        "window_days": days,
        "games": len(games),
        "priced_games": len(priced),
        "sections": [
            {"key": "upsets", "title": "Upset watch",
             "blurb": "Underdogs with the best chance to win outright, from the posted spread.",
             "items": upsets[:PER_SECTION]},
            {"key": "coin_flips", "title": "Coin flips",
             "blurb": f"The closest games on the board - spreads of {COIN_FLIP_SPREAD:g} or less.",
             "items": flips[:PER_SECTION]},
            {"key": "shootouts", "title": "Shootouts",
             "blurb": "The highest totals on the board.",
             "items": [total_item(t, g, "highest total") for t, g in totals[:PER_SECTION]]},
            {"key": "grinders", "title": "Defensive battles",
             "blurb": "The lowest totals on the board.",
             "items": [total_item(t, g, "lowest total") for t, g in list(reversed(totals))[:PER_SECTION]]},
            {"key": "model_gaps", "title": "Where our model disagrees",
             "blurb": ("The biggest gaps between our ratings and the line. Not a betting edge: "
                       "in the backtest the line was more accurate, and the model's side "
                       "covered about half the time."),
             "items": gaps[:PER_SECTION]},
        ],
    }
