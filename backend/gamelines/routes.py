"""
HTTP routes for league-generic game lines: /leagues/{league}/...

Served only for leagues that are live (or previewed, core/leagues.py) and
stored in the generic tables. NFL/NBA keep their existing routes.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from core import leagues
from database.db_updater import SessionLocal
from gamelines import board as slate_board, engine, sports
from gamelines.models import LeagueGame

router = APIRouter()


def _db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _league(league: str):
    league = (league or "").lower()
    if not leagues.is_live(league) or leagues.get(league).storage != "gamelines":
        raise HTTPException(404, f"No game-lines league '{league}'.")
    return league


def _game(db, league, game_id) -> LeagueGame:
    g = db.query(LeagueGame).filter(LeagueGame.league == league, LeagueGame.id == game_id).first()
    if g is None:
        raise HTTPException(404, "Game not found.")
    return g


@router.get("/leagues/{league}/schedule")
def schedule(league: str, days: int = Query(8, ge=1, le=60), db: Session = Depends(_db)):
    return engine.schedule(db, _league(league), days)


@router.get("/leagues/{league}/games/{game_id}")
def game(league: str, game_id: int, db: Session = Depends(_db)):
    lg = _league(league)
    g = _game(db, lg, game_id)
    teams = engine._teams(db, [g.home_team_id, g.away_team_id])
    return {
        "matchup": engine.matchup(g, teams),
        "markets": list(sports.markets(lg)),
        "home": engine.summary(db, lg, g, g.home_team_id),
        "away": engine.summary(db, lg, g, g.away_team_id),
    }


@router.post("/leagues/{league}/games/{game_id}/price")
def price(league: str, game_id: int, team_id: int, market: str,
          line: Optional[float] = None, direction: Optional[str] = None,
          db: Session = Depends(_db)):
    lg = _league(league)
    g = _game(db, lg, game_id)
    out = engine.price(db, lg, g, team_id, market, line, direction)
    if out is None:
        raise HTTPException(404, "Can't price that market for this game.")
    return out


@router.get("/leagues/{league}/board")
def board(league: str, days: int = Query(8, ge=1, le=21), db: Session = Depends(_db)):
    """The slate board (gamelines/board.py) - what game-lines leagues show
    in place of Top Picks."""
    return slate_board.board(db, _league(league), days)


# --- players (leagues with player markets) ---------------------------------------

def _player(db, league, player_id):
    from gamelines.models import LeaguePlayer
    from gamelines.soccer_identity import player_league
    p = db.query(LeaguePlayer).filter(LeaguePlayer.league == player_league(league), LeaguePlayer.id == player_id).first()
    if p is None:
        raise HTTPException(404, "Player not found.")
    return p


def _opponent(g, team_id, db=None, league=None):
    """The other side. Soccer: his club may be stored under another competition's row."""
    if db is not None and league is not None:
        from gamelines.soccer_identity import same_club
        return g.away_team_id if same_club(db, league, g.home_team_id, team_id) else g.home_team_id
    return g.away_team_id if team_id == g.home_team_id else g.home_team_id


@router.get("/leagues/{league}/players/{player_id}/summary")
def player_summary(league: str, player_id: int, game_id: int, db: Session = Depends(_db)):
    from gamelines import props
    lg = _league(league)
    g, p = _game(db, lg, game_id), _player(db, lg, player_id)
    opp = _opponent(g, p.team_id, db, lg)
    out = {}
    # Every offered market (defaults and "+ Add stat" ones), so an added
    # tile has its number.
    for m in props.markets_for(lg, p.position, include_extra=True):
        r = props.project(db, lg, p.id, m, opp)
        if r is not None:
            out[m] = round(r["mean"], 2 if r["mean"] < 3 else 1)
    return out


@router.get("/leagues/{league}/players/{player_id}/markets")
def player_markets(league: str, player_id: int, db: Session = Depends(_db)):
    """Every market offered for his position (gamelines/props.py), flagged
    `default` when it's on the overlay already - the rest are "+ Add stat".
    Same shape as /nfl/players/{id}/markets."""
    from gamelines import props
    lg = _league(league)
    p = _player(db, lg, player_id)
    defaults = set(props.markets_for(lg, p.position))
    return [{"market": m, "default": m in defaults} for m in props.markets_for(lg, p.position, include_extra=True)]


@router.post("/leagues/{league}/players/{player_id}/price")
def player_price(league: str, player_id: int, game_id: int, market: str,
                 line: Optional[float] = None, direction: Optional[str] = None,
                 db: Session = Depends(_db)):
    from gamelines import props
    from odds import lookup as odds_lookup
    lg = _league(league)
    g, p = _game(db, lg, game_id), _player(db, lg, player_id)
    out = props.price(db, lg, p.id, market, _opponent(g, p.team_id, db, lg), line, direction)
    if out is None:
        raise HTTPException(404, "No history to project that market from.")
    try:
        out["market_lines"] = odds_lookup.lines_for(db, lg, p.id, market.upper())
    except Exception:  # noqa: BLE001
        out["market_lines"] = []
    return out
