"""
Starter vs backup, per game, for role-conditioned projections
(NFLProjectionConfig.role_window).

A game is a STARTER game when the player's position-specific usage clears
the bar below - pass attempts for a QB, touches for a back, snaps for a
receiver or tight end. Games he left early (core/projection_math
.early_exit_flags) are left unlabelled: they say nothing about his role.

Current role = a depth override for his team (rank 1 -> starter, 2+ ->
backup) if one is set, else the role of his most recent labelled game.
"""
from datetime import timedelta
from typing import Dict, List, Optional

from sqlalchemy import func

from core.request_cache import session_memo

STARTER = "starter"
BACKUP = "backup"
ROLE_POSITIONS = ("QB", "RB", "WR", "TE")

# Bars for a starter-level game. QB: a backup rarely throws 15 times unless
# he played most of the game. RB: 12 touches. WR/TE: ~55% of a typical
# 64-snap game.
STARTER_BAR = {"QB": ("pass_attempts", 15), "RB": ("touches", 12), "WR": ("offense_snaps", 35),
               "TE": ("offense_snaps", 35)}

_POS: Dict[str, Optional[str]] = {}
_AVG: Dict[tuple, Optional[float]] = {}


def position_of(db, player_id) -> Optional[str]:
    if player_id not in _POS:
        from football.models import NFLPlayer
        pos = db.query(NFLPlayer.position).filter(NFLPlayer.id == player_id).scalar()
        pos = (pos or "").upper()
        _POS[player_id] = "RB" if pos == "FB" else pos or None
    return _POS[player_id]


def _usage(stat_row, measure):
    if measure == "touches":
        return (stat_row.rushing_attempts or 0) + (stat_row.targets or 0)
    return getattr(stat_row, measure, 0) or 0


def game_role(position, stat_row, cut_short=False) -> Optional[str]:
    bar = STARTER_BAR.get(position or "")
    if bar is None or cut_short:
        return None
    measure, threshold = bar
    if measure == "offense_snaps" and not stat_row.offense_snaps:
        return None                      # snap counts missing: unknown, not backup
    return STARTER if _usage(stat_row, measure) >= threshold else BACKUP


def current_role(db, player_id, team_abbr, game_roles: List[Optional[str]]) -> Optional[str]:
    if team_abbr:
        rank = _team_overrides(db, team_abbr).get(str(player_id))
        if rank is not None:
            return STARTER if rank == 1 else BACKUP
    return next((r for r in game_roles if r), None)


@session_memo
def _team_overrides(db, team_abbr) -> Dict[str, int]:
    """One query per team per request, not one per projection."""
    from football.models import NFLDepthOverride
    from sqlalchemy.exc import SQLAlchemyError
    try:
        return {str(pid): rank for pid, rank in db.query(NFLDepthOverride.player_id, NFLDepthOverride.rank)
                .filter(NFLDepthOverride.team_abbr == team_abbr)}
    except SQLAlchemyError:
        # No overrides table yet (a database not booted since it was added):
        # no overrides, not a failed projection. Roll back so the session's
        # transaction stays usable.
        db.rollback()
        return {}


def role_changed(current, game_roles) -> bool:
    """True when the current role differs from the majority of his window."""
    labelled = [r for r in game_roles if r]
    if not current or not labelled:
        return False
    other = sum(1 for r in labelled if r != current)
    return other > len(labelled) / 2


def league_average(db, position, stat_col, role, as_of=None) -> Optional[float]:
    """Mean of stat_col across all players' games in this position+role over
    the year before as_of (walk-forward safe). Cached per ISO week."""
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats as S
    bar = STARTER_BAR.get(position or "")
    if bar is None:
        return None
    end = as_of or __import__("core.clock", fromlist=["sports_today"]).sports_today()
    key = (position, stat_col, role, end.isocalendar()[:2])
    if key in _AVG:
        return _AVG[key]
    col = getattr(S, stat_col, None)
    if col is None:
        _AVG[key] = None
        return None
    measure, threshold = bar
    usage = (S.rushing_attempts + S.targets) if measure == "touches" else getattr(S, measure)
    cond = usage >= threshold if role == STARTER else usage < threshold
    q = (db.query(func.avg(col)).join(NFLGame, S.game_id == NFLGame.id).join(NFLPlayer, S.player_id == NFLPlayer.id)
         .filter(NFLPlayer.position.in_(["RB", "FB"] if position == "RB" else [position]),
                 NFLGame.game_date < end, NFLGame.game_date >= end - timedelta(days=365), cond))
    if role == BACKUP:
        q = q.filter(usage > 0)          # appeared, at least
    v = q.scalar()
    _AVG[key] = float(v) if v is not None else None
    return _AVG[key]
