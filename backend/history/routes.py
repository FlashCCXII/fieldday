"""Past weeks: archived projections vs actual results (item 18)."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database.db_updater import SessionLocal
from history import report

router = APIRouter()

SUPPORTED = ("nfl", "nba", "wnba", "mlb", "nhl", "cfb", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")   # sports with player projections


def _db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _league(league: str) -> str:
    lg = (league or "").lower()
    if lg not in SUPPORTED:
        raise HTTPException(400, f"Past weeks are available for {', '.join(s.upper() for s in SUPPORTED)} only.")
    return lg


@router.get("/history/weeks")
def history_weeks(league: str = Query("nfl"), db: Session = Depends(_db)):
    return report.weeks(db, _league(league))


@router.get("/history/week")
def history_week(season: int, week: int, league: str = Query("nfl"), db: Session = Depends(_db)):
    # Regular users: plain cards (23e). The technical scorecard is admin-only:
    # GET /admin/metrics/history/week (main.py), 403 for everyone else.
    return report.public_week(db, _league(league), season, week)
