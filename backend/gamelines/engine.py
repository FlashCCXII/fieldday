"""
Game lines for league-generic leagues (CFB now): schedule, both sides of a
game priced, and single-line pricing for the stepper, slip and bet snapshots.

Same rule as the NFL (football/game_lines.py): where a line is posted, the
market number is the centre - the NFL backtest showed a box-score model can't
beat it - and the ratings model's number is returned beside it as
`model_estimate`. With no posted line (common for FCS opponents and games far
out), the model is the centre and says so (`line_source: "model"`).
"""
import re
from datetime import date, timedelta
from typing import List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session, object_session

from core import branding, clock, records
from gamelines import data, pricing, sports
from gamelines.models import LeagueGame, LeagueTeam

MARKETS = pricing.MARKETS


def _brand(team: Optional[LeagueTeam]) -> dict:
    if team is None:
        return branding.team_brand(None)
    return branding.team_brand(team.abbr or (team.name or "")[:4].upper(), team.color,
                               team.alt_color, team.logo_url)


def _teams(db: Session, ids) -> dict:
    return {t.id: t for t in db.query(LeagueTeam).filter(LeagueTeam.id.in_(list(ids))).all()}


def _records(game: LeagueGame) -> dict:
    db = object_session(game)
    if db is None:
        return {"home_record": None, "away_record": None}
    series = records.league_series(db, game)
    if series:
        # Postseason: the series score, not the regular-season record.
        return {"home_record": series[0], "away_record": series[1]}
    rec = records.league(db, game.league, game.season)
    return {"home_record": rec.get(game.home_team_id), "away_record": rec.get(game.away_team_id)}


def matchup(game: LeagueGame, teams: dict) -> dict:
    home, away = teams.get(game.home_team_id), teams.get(game.away_team_id)
    return {
        "game_id": game.id, "league": game.league,
        # Eastern date from the kickoff where there is one (rows seeded before
        # the fix hold the UTC date until the next refresh).
        "game_date": clock.et_date(game.start_time) or game.game_date,
        "season": game.season, "week": game.week,
        "home_team_id": game.home_team_id, "home_team_name": getattr(home, "name", None),
        "home_team_abbr": getattr(home, "abbr", None), "home_score": game.home_score,
        "away_team_id": game.away_team_id, "away_team_name": getattr(away, "name", None),
        "away_team_abbr": getattr(away, "abbr", None), "away_score": game.away_score,
        "is_final": game.home_score is not None and game.away_score is not None,
        **_records(game),
        "home_brand": _brand(home), "away_brand": _brand(away),
        # start_time is UTC. kickoff_time is Eastern wall clock (it was the UTC
        # hour, so a noon ET kickoff read "4:00p"); start_at lets the client
        # show the viewer's own zone. core/clock.py.
        "kickoff_time": clock.now_et(game.start_time).strftime("%H:%M") if game.start_time else None,
        "start_at": clock.iso_utc(game.start_time),
        # Same convention as the NFL's MatchupOut: HOME margin, positive =
        # home favoured.
        "spread_line": game.market_home_margin,
        "total_line": game.market_total,
    }


# A game that won't be played: postponed/cancelled at the source, an
# "if necessary" playoff game the series made unnecessary, or one the source
# dropped from its schedule (database/mlb_seeder.py marks these).
VOID_STATUSES = {"cancelled", "canceled", "postponed", "removed", "suspended"}
# Playoff slots not decided yet ("NL Low Seed", "Winner Game 3", "TBD").
_PLACEHOLDER = re.compile(r"\b(winner|loser|seed|tbd|tba|low|high|wild ?card)\b", re.I)


def is_placeholder_team(team) -> bool:
    if team is None:
        return True
    return bool(_PLACEHOLDER.search(f"{team.name or ''} {team.abbr or ''}"))


def is_void(game: LeagueGame) -> bool:
    status = str((game.extra or {}).get("status") or "").lower()
    if status in VOID_STATUSES:
        return True
    # Marked complete with no score: it ended without being played.
    return bool(game.completed) and game.home_score is None


def schedule(db: Session, league: str, days: int = 8, today: date = None) -> List[dict]:
    """Upcoming games in the window; else the most recent completed slate.
    Never a void game or an undecided playoff slot."""
    today = today or clock.sports_today()
    q = db.query(LeagueGame).filter(LeagueGame.league == league)
    # Unfinished games stay listed a day past their date (live / 2H bets).
    games = (q.filter(LeagueGame.game_date >= clock.listing_floor(today),
                      LeagueGame.game_date <= today + timedelta(days=days),
                      or_(LeagueGame.game_date >= today, LeagueGame.home_score.is_(None)))
             .order_by(LeagueGame.game_date, LeagueGame.start_time).all())
    if not games:
        # The next scheduled slate (a week from its first date) before the
        # last played one - see main.get_schedule for why.
        first = (q.filter(LeagueGame.game_date > today + timedelta(days=days),
                          LeagueGame.home_score.is_(None))
                 .order_by(LeagueGame.game_date).first())
        if first is not None:
            games = (q.filter(LeagueGame.game_date >= first.game_date,
                              LeagueGame.game_date <= first.game_date + timedelta(days=6),
                              LeagueGame.home_score.is_(None))
                     .order_by(LeagueGame.game_date, LeagueGame.start_time).all())
    if not games:
        last = (q.filter(LeagueGame.home_score.isnot(None))
                .order_by(LeagueGame.game_date.desc()).first())
        if last is not None:
            games = (q.filter(LeagueGame.game_date >= last.game_date - timedelta(days=6),
                              LeagueGame.game_date <= last.game_date,
                              LeagueGame.home_score.isnot(None))
                     .order_by(LeagueGame.game_date).all())
    teams = _teams(db, {g.home_team_id for g in games} | {g.away_team_id for g in games})
    games = [g for g in games if not is_void(g)
             and not is_placeholder_team(teams.get(g.home_team_id))
             and not is_placeholder_team(teams.get(g.away_team_id))]
    return [matchup(g, teams) for g in games]


def _model(db: Session, league: str, game: LeagueGame) -> Optional[dict]:
    # Rated as of the game's date: for a future game that's everything played
    # so far; for a past one, what the model knew beforehand.
    r = data.fitted(db, league, min(game.game_date, clock.sports_today() + timedelta(days=1)), game.season)
    if not r:
        return None
    return r.predict(data.team_key(db, league, game.home_team_id),
                     data.team_key(db, league, game.away_team_id), bool(game.neutral_site))


def price(db: Session, league: str, game: LeagueGame, team_id: int, market: str,
          line=None, direction=None) -> Optional[dict]:
    """One market from one team's side, market-anchored where a line exists."""
    market = market.upper()
    if market not in sports.markets(league) or team_id not in (game.home_team_id, game.away_team_id):
        return None
    is_home = team_id == game.home_team_id
    sign = 1.0 if is_home else -1.0
    model = _model(db, league, game)
    posted = game.market_home_margin is not None and game.market_total is not None
    if posted and not (pricing.GAME_LINE_CENTRE == "model" and model):
        margin, total, source = sign * game.market_home_margin, game.market_total, "market"
    elif model:
        margin, total, source = sign * model["margin"], model["total"], "model"
    else:
        return None

    priced = pricing.price(league, market, margin, total, line, direction)
    team_pts, opp_pts = total / 2 + margin / 2, total / 2 - margin / 2

    def pick(m, t):
        return {"SPREAD": m, "COMBINED_SCORE": t, "TEAM_POINTS": t / 2 + m / 2, "MONEYLINE": m}.get(market)

    model_value = pick(sign * model["margin"], model["total"]) if model else None
    market_value = pick(sign * game.market_home_margin, game.market_total) if posted else None
    ladder = priced["ladder"]
    fair = ladder["fair_line"] if ladder else None
    if source == "market" and market in ("SPREAD", "COMBINED_SCORE"):
        fair = market_value                     # the posted number is the 50/50 line
    teams = _teams(db, [game.home_team_id, game.away_team_id])
    winner = None
    if market == "MONEYLINE":
        fav = team_id if margin >= 0 else (game.away_team_id if is_home else game.home_team_id)
        winner = getattr(teams.get(fav), "name", None)

    breakdown = None
    if model and market == "SPREAD":
        # "How we got here" for the model's number (core/breakdown.py shape).
        own = model["home_rating"] if is_home else model["away_rating"]
        opp = model["away_rating"] if is_home else model["home_rating"]
        breakdown = [
            {"key": "rating", "label": "Team rating", "kind": "start", "value": round(own, 2)},
            {"key": "opponent", "label": "Opponent rating", "kind": "add", "delta": round(-opp, 2)},
            {"key": "home", "label": "Home field" if is_home else "Road game",
             "kind": "add", "delta": round(sign * model["hfa"], 2)},
            {"key": "final", "label": "Model margin", "kind": "final",
             "value": round(sign * model["margin"], 2)},
        ]
        breakdown = [s for s in breakdown if s["kind"] != "add" or abs(s["delta"]) > 1e-9]

    return {
        # Yes/no markets (DRAW, BTTS): the headline is the chance, in %.
        "projected_stat": round(priced["mean"], 1) if market != "MONEYLINE" else 0.0,
        "upper_bound": round(priced["mean"] + priced["sd"], 1),
        "lower_bound": round(priced["mean"] - priced["sd"], 1),
        "likelihood": priced["likelihood"],
        "fair_line": fair,
        "ladder": ladder,
        "line_source": source,
        "market_line": round(market_value, 1) if market_value is not None else None,
        "model_estimate": round(model_value, 1) if model_value is not None else None,
        "breakdown": breakdown,
        "analysis": {
            "team_projected_score": round(team_pts, 1),
            "opponent_projected_score": round(opp_pts, 1),
            "winner_name": winner,
        },
    }


def summary(db: Session, league: str, game: LeagueGame, team_id: int) -> dict:
    """Headline number per market for one side (the market tiles)."""
    out = {}
    for m in sports.markets(league):
        p = price(db, league, game, team_id, m)
        if p is None:
            continue
        out[m] = p["analysis"]["winner_name"] if m == "MONEYLINE" else p["projected_stat"]
    return out
