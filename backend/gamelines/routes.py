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
from gamelines import board as slate_board, engine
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
        "markets": list(engine.MARKETS),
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
