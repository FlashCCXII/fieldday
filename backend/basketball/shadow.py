"""
NBA phase D2 (docs/ABSENCE-ANALYSIS-PLAN.md): the prospective shadow test of the
"calibrated" teammates-out boost.

Phase D measured how much of the boost's extra shows up: PTS 0.950, REB 0.567,
AST 0.701. Those are the weights here, one per stat (decided 5 Nov 2026,
before any shadow data). The boost's minutes model is FROZEN the first time a
snapshot run needs it: fitted on every season so far (new absences only), stored
in the database, never refitted.

Every live NBA snapshot in the slice (a rotation teammate newly Out on the
live feed) also records the calibrated projection. Users only ever see the
normal one. Scored by analysis/nba_shadow_report.py on games after the freeze.
"""
from typing import Optional

FROZEN_KEY = "frozen:nba_calibrated"
WEIGHTS = {"pts": 0.950, "reb": 0.567, "ast": 0.701}
SHADOW_MARKETS = {"pts": "points", "reb": "rebounds", "ast": "assists"}


def frozen(db, fit=None) -> Optional[dict]:
    """The frozen set, fitting and storing it on first use. None if there's nothing to fit on."""
    import json
    from datetime import datetime, timezone
    from hub.cache import HubCache
    row = db.get(HubCache, FROZEN_KEY)
    if row is not None:
        return json.loads(row.payload)
    payload = (fit or _fit)(db)
    if not payload or not (payload.get("alpha_same") or payload.get("alpha_other")):
        return None
    payload = {**payload, "weights": dict(WEIGHTS),
               "fitted_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat()}
    db.merge(HubCache(key=FROZEN_KEY, payload=json.dumps(payload), computed_at=datetime.now(timezone.utc)))
    db.commit()
    return payload


def _fit(db) -> dict:
    """The same point estimates analysis/absence_fit.fit returns (OLS, shrunk, floored at 0), on every season."""
    from sqlalchemy import func
    from analysis import absence_fit
    from basketball.models import Game
    from core import absence
    rows = absence_fit.nba_rows(db, fresh_only=True)
    if not rows:
        return {}
    _, a_s, a_o = absence_fit.ols(rows)
    n_abs = sum(1 for r in rows if r["x_same"] or r["x_other"])
    through = db.query(func.max(Game.game_date)).filter(Game.home_team_score.isnot(None)).scalar()
    return {"alpha_same": max(0.0, absence.shrink(a_s, n_abs)), "alpha_other": max(0.0, absence.shrink(a_o, n_abs)),
            "n_absence_rows": n_abs, "seasons": sorted({r["season"] for r in rows}),
            "games_through": through.isoformat() if through else None}


def coeffs_of(f: dict):
    from analysis.absence_fit import SPORTS
    from core import absence
    return absence.Coeffs(alpha_same=f["alpha_same"], alpha_other=f["alpha_other"], cap=SPORTS["nba"]["cap"],
                          ceiling=SPORTS["nba"]["ceiling"])


def shadow(db, player_id, opponent_id: int, market: str, is_home: bool, f: Optional[dict]) -> Optional[dict]:
    """
    Off and calibrated projections for one live NBA player-market, from the same
    engine call with only the boost switched on, or None outside the slice.
    """
    from dataclasses import replace
    from basketball import absence as nba_absence
    from basketball.projection_engine import DEFAULT_CONFIG, project_player_stat
    if market not in SHADOW_MARKETS or not f:
        return None
    col, w = SHADOW_MARKETS[market], f["weights"][market]
    token = nba_absence._SHADOW_COEFFS.set(coeffs_of(f))
    try:
        on = project_player_stat(db, int(player_id), opponent_id, col, bool(is_home),
                                 config=replace(DEFAULT_CONFIG, w_absence=w, absence_fresh_only=True))
    finally:
        nba_absence._SHADOW_COEFFS.reset(token)
    if not on or not on.get("teammates_out"):
        return None                       # not in the slice
    off = project_player_stat(db, int(player_id), opponent_id, col, bool(is_home), config=DEFAULT_CONFIG)
    if not off:
        return None
    return {"off": [round(off["projected"], 4), round(off["sd"], 4)],
            "on": [round(on["projected"], 4), round(on["sd"], 4)],
            "factor": on.get("absence_factor"), "w": w, "phase": "new", "fitted_at": f.get("fitted_at"),
            "absent": [{"player_id": a.get("player_id"), "name": a.get("name"), "status": a.get("status")}
                       for a in on["teammates_out"]]}
