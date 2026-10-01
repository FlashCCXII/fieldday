"""
The slate board, for every league: the week's games sorted by facts read off
the posted lines. CFB shows it in place of Top Picks; NFL and NBA show it
beside them (football/board.py and basketball/board.py build the rows).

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

# Margin sd for the win probabilities. NFL and CFB are measured against
# closing lines (gamelines/pricing.py). NBA is NOT measured here - we hold no
# historical NBA lines - so it uses 12.0, the commonly cited residual of NBA
# results around the closing spread. Upset percentages for the NBA carry
# that assumption.
SD_MARGIN = {"nfl": pricing.SDS["nfl"][0], "cfb": pricing.SDS["cfb"][0], "nba": 12.0}

GAP_BLURB = {
    "cfb": ("The biggest gaps between our ratings and the line. Not a betting edge: "
            "in the backtest the line was more accurate, and the model's side "
            "covered about half the time."),
    "nfl": ("The biggest gaps between our projected score and the line. Not a betting edge: "
            "in the NFL backtest the posted line was more accurate than our model."),
    "nba": ("The biggest gaps between our projected score and the line. Not a betting edge: "
            "our NBA team model has never been tested against posted lines."),
}

PER_SECTION = 5
UPSET_FLOOR = 0.25          # below this an underdog isn't a live upset
COIN_FLIP_SPREAD = 3.5


def _win_prob(league: str, home_margin: float) -> float:
    return 1 - NormalDist(home_margin, SD_MARGIN[league]).cdf(0.0)


def build(league: str, rows: List[dict], games_total: int, days: int) -> dict:
    """
    The board from league-neutral rows:
      {"matchup": dict, "home_id", "away_id", "home_name", "away_name",
       "margin": home-positive posted margin, "total": posted total,
       "model_margin": home-positive model margin or None}
    Rows without a posted margin AND total are not "priced" and only count.
    """
    def item(r, team_id, market, headline, detail, value):
        side = "home" if team_id == r["home_id"] else "away"
        return {"game": r["matchup"], "team_id": team_id,
                "team_name": r["home_name"] if side == "home" else r["away_name"],
                "side": side, "market": market, "headline": headline, "detail": detail, "value": value}

    priced = [r for r in rows if r.get("margin") is not None and r.get("total") is not None]
    upsets, flips, totals, gaps = [], [], [], []
    for r in priced:
        m, t = float(r["margin"]), float(r["total"])
        p_home = _win_prob(league, m)
        fav_home = m > 0
        dog = r["away_id"] if fav_home else r["home_id"]
        fav_name = r["home_name"] if fav_home else r["away_name"]
        p_dog = 1 - p_home if fav_home else p_home
        if m != 0 and p_dog >= UPSET_FLOOR:
            upsets.append(item(r, dog, "MONEYLINE", f"{round(p_dog * 100)}% to win",
                               f"+{abs(m):g} underdog vs {fav_name}", p_dog))
        if abs(m) <= COIN_FLIP_SPREAD:
            fav = r["home_id"] if m >= 0 else r["away_id"]
            flips.append(item(r, fav, "SPREAD",
                              "Pick'em" if m == 0 else f"{fav_name} -{abs(m):g}",
                              f"{round(max(p_home, 1 - p_home) * 100)}% / "
                              f"{round(min(p_home, 1 - p_home) * 100)}% to win", abs(m)))
        totals.append((t, r))
        mm = r.get("model_margin")
        if mm is not None:
            gap = mm - m                       # + : model likes home more than the line
            side = r["home_id"] if gap > 0 else r["away_id"]
            name = r["home_name"] if gap > 0 else r["away_name"]
            model_side = mm if gap > 0 else -mm
            line_side = m if gap > 0 else -m
            gaps.append(item(r, side, "SPREAD", f"Model {model_side:+.1f} vs line {line_side:+g}",
                             f"our model rates {name} {abs(gap):.1f} pts better than the line does",
                             abs(gap)))

    upsets.sort(key=lambda x: -x["value"])
    flips.sort(key=lambda x: x["value"])
    totals.sort(key=lambda x: -x[0])
    gaps.sort(key=lambda x: -x["value"])

    def total_item(t, r, label):
        return item(r, r["home_id"], "COMBINED_SCORE", f"O/U {t:g}", label, t)

    return {
        "window_days": days,
        "games": games_total,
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
             "items": [total_item(t, r, "highest total") for t, r in totals[:PER_SECTION]]},
            {"key": "grinders", "title": "Defensive battles",
             "blurb": "The lowest totals on the board.",
             "items": [total_item(t, r, "lowest total") for t, r in list(reversed(totals))[:PER_SECTION]]},
            {"key": "model_gaps", "title": "Where our model disagrees",
             "blurb": GAP_BLURB.get(league, GAP_BLURB["nba"]),
             "items": gaps[:PER_SECTION]},
        ],
    }


def board(db: Session, league: str, days: int = 8, today: date = None) -> dict:
    """Game-lines leagues (CFB), from league_games."""
    today = today or clock.sports_today()
    now = datetime.now(timezone.utc)
    games = (db.query(LeagueGame)
             .filter(LeagueGame.league == league, LeagueGame.home_score.is_(None),
                     LeagueGame.game_date >= today,
                     LeagueGame.game_date <= today + timedelta(days=days))
             .order_by(LeagueGame.game_date).all())
    # Games under way are priced off pre-game lines - not what a live bettor
    # needs - so the board drops them at kickoff (they stay on the schedule).
    games = [g for g in games if not (g.start_time and clock.has_started(clock.iso_utc(g.start_time), now))]
    teams = engine._teams(db, {g.home_team_id for g in games} | {g.away_team_id for g in games})
    rows = []
    for g in games:
        has_line = g.market_home_margin is not None and g.market_total is not None
        model = engine._model(db, league, g) if has_line else None
        rows.append({"matchup": engine.matchup(g, teams), "home_id": g.home_team_id, "away_id": g.away_team_id,
                     "home_name": getattr(teams.get(g.home_team_id), "name", None),
                     "away_name": getattr(teams.get(g.away_team_id), "name", None),
                     "margin": g.market_home_margin, "total": g.market_total,
                     "model_margin": model["margin"] if model else None})
    return build(league, rows, len(games), days)
