"""
Reading league-generic games into the rating model, with a per-request memo
so a screen that prices four markets for one game fits the ratings once.
"""
from datetime import date
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from core.request_cache import session_memo
from gamelines import ratings, sports
from gamelines.models import LeagueGame, LeagueTeam

# Teams are rated by the SOURCE's team id (LeagueTeam.ext_id), not our row id:
# rows are per league, and a pooled sport (soccer) has Barcelona once in La
# Liga and again in the Champions League - the same team, one rating.


@session_memo
def ext_ids(db: Session, pool: tuple) -> Dict[int, str]:
    return {tid: ext for tid, ext in db.query(LeagueTeam.id, LeagueTeam.ext_id)
            .filter(LeagueTeam.league.in_(list(pool))).all()}


@session_memo
def results(db: Session, league: str) -> List[ratings.GameResult]:
    pool = sports.config(league)["pool"]
    ext = ext_ids(db, pool)
    rows = (db.query(LeagueGame)
            .filter(LeagueGame.league.in_(list(pool)), LeagueGame.home_score.isnot(None),
                    LeagueGame.away_score.isnot(None))
            .order_by(LeagueGame.game_date).all())
    out = []
    for g in rows:
        # Rated on regulation / 90-minute scores where they differ.
        hs = g.home_score_reg if g.home_score_reg is not None else g.home_score
        aw = g.away_score_reg if g.away_score_reg is not None else g.away_score
        out.append(ratings.GameResult(date=g.game_date, season=g.season, home=ext.get(g.home_team_id),
                                      away=ext.get(g.away_team_id), home_pts=float(hs),
                                      away_pts=float(aw), neutral=bool(g.neutral_site)))
    return [r for r in out if r.home is not None and r.away is not None]


@session_memo
def priors(db: Session, league: str) -> Dict[str, float]:
    pool = sports.config(league)["pool"]
    cls = dict(db.query(LeagueTeam.ext_id, LeagueTeam.classification)
               .filter(LeagueTeam.league.in_(list(pool))).all())
    return ratings.priors_from_classification(cls)


@session_memo
def fitted(db: Session, league: str, as_of: date, season: int) -> Optional[ratings.Ratings]:
    cfg = sports.config(league)
    return ratings.fit(results(db, league), as_of, season, priors(db, league),
                       margin_cap=cfg["margin_cap"], ridge=cfg["ridge"], prior_weight=cfg["prior_weight"])


def team_key(db: Session, league: str, team_id: int) -> Optional[str]:
    """Our team row id -> the key ratings are fitted on."""
    return ext_ids(db, sports.config(league)["pool"]).get(team_id)
