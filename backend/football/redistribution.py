"""
Teammate out -> more for everyone else (v1, proportional).

When a pass-catcher or back is ruled out, his share of the team's
opportunities doesn't vanish - it goes to whoever's left. v1 hands it out in
proportion to existing shares:

  pool       targets (WR + TE + RB together, so a WR1 out also lifts the TE
             and backs - the spillover comes free) for target-driven stats;
             carries (RBs) for rushing stats
  shares     each player's share of the TEAM's pool over its last
             SHARE_GAMES games (team games, walk-forward)
  absent     P(misses) by designation: Out 1.0, Doubtful 0.75. Questionable
             doesn't move the mean (they usually play) - it's surfaced, not
             priced.
  boost      my_share' = my_share + missing x my_share / remaining
             multiplier = 1 + missing / remaining, capped at MAX_BOOST

Applied as a multiplier on the volume stats below, scaled by
NFLProjectionConfig.w_redistribution (0 = off until the backtest - run on
games where a teammate was actually out - says otherwise).
"""
from datetime import date
from typing import List, Optional, Tuple

from sqlalchemy import desc, func, or_

from core.request_cache import session_memo

SHARE_GAMES = 6
MAX_BOOST = 1.5
MISS_PROB = {"Out": 1.0, "Doubtful": 0.75}

TARGET_STATS = {"targets", "receptions", "receiving_yards", "receiving_tds"}
CARRY_STATS = {"rushing_attempts", "rushing_yards", "rushing_tds"}
TARGET_POSITIONS = ("WR", "TE", "RB", "FB")
CARRY_POSITIONS = ("RB", "FB")


def pool_for(stat_col: str) -> Optional[str]:
    if stat_col in TARGET_STATS:
        return "targets"
    if stat_col in CARRY_STATS:
        return "rushing_attempts"
    return None


@session_memo
def team_shares(db, team_abbr: str, measure: str, before: Optional[date]) -> dict:
    """{player_id: share of the team's `measure` over its last SHARE_GAMES games}."""
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats as S
    positions = TARGET_POSITIONS if measure == "targets" else CARRY_POSITIONS
    gq = db.query(NFLGame.id).filter(or_(NFLGame.home_team_abbr == team_abbr, NFLGame.away_team_abbr == team_abbr),
                                     NFLGame.home_score.isnot(None))
    if before is not None:
        gq = gq.filter(NFLGame.game_date < before)
    game_ids = [g for (g,) in gq.order_by(desc(NFLGame.game_date)).limit(SHARE_GAMES).all()]
    if not game_ids:
        return {}
    col = getattr(S, measure)
    rows = (db.query(S.player_id, func.sum(col)).join(NFLPlayer, NFLPlayer.id == S.player_id)
            .filter(S.game_id.in_(game_ids), S.team_abbr == team_abbr, NFLPlayer.position.in_(positions))
            .group_by(S.player_id).all())
    total = sum(float(v or 0) for _, v in rows)
    return {str(pid): float(v or 0) / total for pid, v in rows if total > 0 and v}


@session_memo
def statuses(db, player_ids: tuple, season: int, week: int, backtest: bool) -> dict:
    from football.models import NFLInjury
    q = db.query(NFLInjury.player_id, NFLInjury.report_status).filter(
        NFLInjury.player_id.in_(list(player_ids)), NFLInjury.season == season, NFLInjury.week == week)
    if backtest:
        q = q.filter(NFLInjury.as_of_safe.is_(True))
    return {str(pid): st for pid, st in q.all() if st}


def boost(db, player_id: str, team_abbr: str, stat_col: str, game, as_of=None) -> Tuple[float, List[dict]]:
    """(raw multiplier before weighting, [{player_id, name, status, share}] of absent teammates)."""
    measure = pool_for(stat_col)
    if measure is None or not team_abbr or game is None or game.season is None or game.week is None:
        return 1.0, []
    shares = team_shares(db, team_abbr, measure, as_of)
    mine = shares.get(str(player_id))
    if not mine:
        return 1.0, []
    st = statuses(db, tuple(sorted(shares)), game.season, game.week, as_of is not None)
    if MISS_PROB.get(st.get(str(player_id)), 0) >= 1.0:
        return 1.0, []                      # he's the one out
    missing, remaining, absent = 0.0, 0.0, []
    for pid, share in shares.items():
        p_out = MISS_PROB.get(st.get(pid), 0.0)
        missing += p_out * share
        remaining += (1 - p_out) * share
        if p_out and pid != str(player_id):
            absent.append({"player_id": pid, "status": st.get(pid), "share": round(share, 3)})
    if not absent or remaining <= 0:
        return 1.0, []
    from football.models import NFLPlayer
    names = dict(db.query(NFLPlayer.id, NFLPlayer.display_name)
                 .filter(NFLPlayer.id.in_([a["player_id"] for a in absent])).all())
    for a in absent:
        a["name"] = names.get(a["player_id"], a["player_id"])
    return min(MAX_BOOST, 1 + missing / remaining), absent
