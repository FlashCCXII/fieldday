"""
Reading league-generic games into the rating model, with a per-request memo
so a screen that prices four markets for one game fits the ratings once.
"""
from datetime import date
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from core.request_cache import session_memo
from gamelines import ratings
from gamelines.models import LeagueGame, LeagueTeam


@session_memo
def results(db: Session, league: str) -> List[ratings.GameResult]:
    rows = (db.query(LeagueGame)
            .filter(LeagueGame.league == league, LeagueGame.home_score.isnot(None),
                    LeagueGame.away_score.isnot(None))
            .order_by(LeagueGame.game_date).all())
    return [ratings.GameResult(date=g.game_date, season=g.season, home=g.home_team_id,
                               away=g.away_team_id, home_pts=float(g.home_score),
                               away_pts=float(g.away_score), neutral=bool(g.neutral_site))
            for g in rows]


@session_memo
def priors(db: Session, league: str) -> Dict[int, float]:
    cls = dict(db.query(LeagueTeam.id, LeagueTeam.classification)
               .filter(LeagueTeam.league == league).all())
    return ratings.priors_from_classification(cls)


@session_memo
def fitted(db: Session, league: str, as_of: date, season: int) -> Optional[ratings.Ratings]:
    return ratings.fit(results(db, league), as_of, season, priors(db, league))
