"""
NFL teammates out, v3 "tiered" (item 27b; phase 2 test A in
docs/ABSENCE-ANALYSIS-PLAN.md).

The two-part model that passed the target-level study (4 Nov 2026):

    predicted targets = (his share + share gain) x (team volume + volume change)

  share gain     by (absentee tier, his role, game 1 vs 2+ of the absence)
  volume change  by (absentee tier, game 1 vs 2+)
  tiers          WR1, WR2, TE1, RB1 - from the team's prior games that season,
                 ranked by volume per game PLAYED (a WR1 who has missed games
                 stays the WR1)
  roles          WR1, WR2, WR3, TE1, RB1, other

Both effects are fitted by analysis/nfl_absence_study.py --write and stored
per season in core/absence_coeffs.json ("nfl_tiered"): the set used for a
game in season S was trained only on seasons before S. A backtest game in a
season with no such set gets no adjustment (no look-ahead); live uses
"latest".

Absences come from PRE-GAME designations (Out 1.0, Doubtful 0.75) - the real
case, not the box score. Targets-driven stats only. Applied with
NFLProjectionConfig.redistribution_mode = "tiered" and w_redistribution.
"""
from collections import Counter, defaultdict
from typing import List, Optional, Tuple

from sqlalchemy import desc, or_

from contextvars import ContextVar

from core.request_cache import session_memo

WINDOW, MIN_PRIOR = 6, 3
SHARE_TIERS = ("WR1", "WR2", "TE1", "RB1")
CLIP = (0.5, 1.5)
P_OUT = {"Out": 1.0, "Doubtful": 0.75}
_SHADOW_EFFECTS: ContextVar = ContextVar("tiered_shadow_effects", default=None)


def active(a) -> bool:
    return (a.get("snaps") or 0) > 0 or (a.get("tgt") or 0) > 0 or (a.get("rush") or 0) > 0 or (a.get("pass") or 0) > 0


def tiers_and_roles(prior, pos):
    """
    Roles from the team's prior games. A player's share is his per-game
    volume IN GAMES HE PLAYED over the team's per-game volume, so a WR1 who
    has already missed two games is still the WR1 (by raw window share he'd
    slide to WR2 and his continuing absence would be mislabelled).
    -> ({tier: player}, {player: role})
    """
    tot = defaultdict(float)
    by = defaultdict(lambda: defaultdict(float))
    played = Counter()
    for g in prior:
        for pid, a in g["players"].items():
            if active(a):
                played[pid] += 1
            for k in ("tgt", "rush", "pass"):
                by[pid][k] += a[k]
                tot[k] += a[k]
    n = len(prior)
    share = lambda pid, k: (by[pid][k] / played[pid]) / (tot[k] / n) if tot[k] and played[pid] else 0.0  # noqa: E731
    out, roles = {}, {}
    wrs = sorted((p for p in by if pos.get(p) == "WR"), key=lambda p: -share(p, "tgt"))
    for i, p in enumerate(wrs[:3]):
        if share(p, "tgt") >= 0.08:
            roles[p] = f"WR{i + 1}"
            if i < 2:
                out[f"WR{i + 1}"] = p
    te = max((p for p in by if pos.get(p) == "TE"), key=lambda p: share(p, "tgt"), default=None)
    if te and share(te, "tgt") >= 0.08:
        out["TE1"] = te
        roles[te] = "TE1"
    rb = max((p for p in by if pos.get(p) in ("RB", "FB")), key=lambda p: share(p, "rush"), default=None)
    if rb and share(rb, "rush") >= 0.25:
        out["RB1"] = rb
        roles[rb] = "RB1"
    qb = max((p for p in by if pos.get(p) == "QB"), key=lambda p: share(p, "pass"), default=None)
    if qb and share(qb, "pass") >= 0.5:
        out["QB1"] = qb
    return out, roles


def phase(game_number: int) -> str:
    return "new" if game_number == 1 else "ongoing"


def key_share(tier, role, ph):
    return f"{tier}|{role}|{ph}"


def key_vol(tier, ph):
    return f"{tier}|{ph}"


def multiplier(s: float, T0: float, absent: List[dict], role: str, eff: dict) -> float:
    """
    V2 / V0 for one player: ((s + gain) x (T0 + dvol)) / (s x T0).
    absent: [{"tier", "phase", "p_out"}]; eff: {"share": {...}, "vol": {...}}.
    """
    if s <= 0 or T0 <= 0 or not absent or not eff:
        return 1.0
    gain = sum(a["p_out"] * eff.get("share", {}).get(key_share(a["tier"], role, a["phase"]), 0.0) for a in absent)
    dvol = sum(a["p_out"] * eff.get("vol", {}).get(key_vol(a["tier"], a["phase"]), 0.0) for a in absent)
    m = (max(0.0, s + gain) * max(1.0, T0 + dvol)) / (s * T0)
    return min(CLIP[1], max(CLIP[0], m))


def effects_for(season: Optional[int], backtest: bool) -> Optional[dict]:
    """The coefficient set trained only on seasons before `season` (backtest), or the latest (live).
    Inside shadow() only: the frozen set (a context variable, so it never leaks to other requests)."""
    override = _SHADOW_EFFECTS.get()
    if override is not None:
        return override
    from core import absence
    raw = absence._file().get("nfl_tiered") or {}
    if not backtest:
        return raw.get("latest")
    return (raw.get("by_season") or {}).get(str(season))


# --- data -------------------------------------------------------------------------------

@session_memo
def team_window(db, team_abbr: str, season: int, week: int) -> list:
    """The team's last WINDOW games this season before `week`, oldest first, as activity dicts."""
    from football.models import NFLGame, NFLPlayerGameStats as S
    gids = [gid for (gid,) in db.query(NFLGame.id).filter(
        or_(NFLGame.home_team_abbr == team_abbr, NFLGame.away_team_abbr == team_abbr),
        NFLGame.season == season, NFLGame.week < week, NFLGame.home_score.isnot(None),
    ).order_by(desc(NFLGame.week)).limit(WINDOW).all()]
    if not gids:
        return []
    by_game = {gid: {} for gid in gids}
    for gid, pid, tgt, rush, pas, snaps in db.query(S.game_id, S.player_id, S.targets, S.rushing_attempts,
                                                    S.pass_attempts, S.offense_snaps).filter(
            S.game_id.in_(gids), S.team_abbr == team_abbr):
        by_game[gid][pid] = {"tgt": tgt or 0, "rush": rush or 0, "pass": pas or 0, "snaps": snaps or 0}
    return [{"game": gid, "players": by_game[gid]} for gid in reversed(gids)]


@session_memo
def _positions(db, ids: tuple) -> dict:
    from football.models import NFLPlayer
    return {pid: (pos, name) for pid, pos, name in
            db.query(NFLPlayer.id, NFLPlayer.position, NFLPlayer.display_name).filter(NFLPlayer.id.in_(list(ids)))}


def _designations(db, ids, game, backtest: bool) -> dict:
    """{player: 'Out'|'Doubtful'|...} pre-game. Backtest: nflverse rows safe as of kickoff.
    Live: nflverse plus the live feed, the worse of the two."""
    from football import redistribution
    st = dict(redistribution.statuses(db, tuple(sorted(ids)), game.season, game.week, backtest))
    if not backtest:
        from availability import status as avail
        for ref, row in avail.current(db, "nfl", ids).items():
            st[ref] = avail.worse(st.get(ref), row["label"])
    return st


def boost(db, player_id: str, team_abbr: Optional[str], game, as_of=None, effects=None) -> Tuple[float, List[dict], float]:
    """(targets multiplier, [{name, tier, phase, status}] of absent tier players, sd factor)."""
    if not team_abbr or game is None or game.season is None or game.week is None:
        return 1.0, [], 1.0
    prior = team_window(db, team_abbr, game.season, game.week)
    if len(prior) < MIN_PRIOR:
        return 1.0, [], 1.0
    ids = sorted({pid for g in prior for pid in g["players"]})
    info = _positions(db, tuple(ids))
    pos = {pid: p for pid, (p, _) in info.items()}
    tiers, roles = tiers_and_roles(prior, pos)
    backtest = as_of is not None
    st = _designations(db, list(tiers.values()), game, backtest)
    last = prior[-1]["players"]
    absent = []
    for tier in SHARE_TIERS:
        pid = tiers.get(tier)
        if not pid or pid == str(player_id):
            continue
        p_out = P_OUT.get(st.get(pid) or "", 0.0)
        if (st.get(pid) or "").lower().startswith("out"):
            p_out = 1.0
        if not p_out:
            continue
        ph = "new" if pid in last and active(last[pid]) else "ongoing"
        absent.append({"tier": tier, "phase": ph, "p_out": p_out, "player_id": pid,
                       "name": info.get(pid, (None, pid))[1] or pid, "status": st.get(pid)})
    if not absent:
        return 1.0, [], 1.0
    played = [g["players"][str(player_id)]["tgt"] for g in prior
              if str(player_id) in g["players"] and active(g["players"][str(player_id)])]
    T0 = sum(a["tgt"] for g in prior for a in g["players"].values()) / len(prior)
    if not played or T0 <= 0:
        return 1.0, absent, 1.0
    s = (sum(played) / len(played)) / T0
    eff = effects if effects is not None else effects_for(game.season, backtest)
    return multiplier(s, T0, absent, roles.get(str(player_id), "other"), eff), absent, 1.0




# --- prospective shadow test (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered 5 Nov 2026) ---
# The coefficients are FROZEN once: fitted on every game played so far the
# first time a snapshot run needs them, stored in the database, never refitted.
# Every live NFL snapshot in the slice then also records what the tiered model
# WOULD have projected. Users only ever see the normal projection. Scored by
# analysis/nfl_shadow_report.py, on games that kick off after the freeze.
FROZEN_KEY = "frozen:nfl_tiered"
SHADOW_MARKETS = {"RECEPTIONS": "receptions", "RECEIVING_YARDS": "receiving_yards", "TARGETS": "targets"}


def frozen_effects(db, fit=None) -> Optional[dict]:
    """The frozen set, fitting and storing it on first use. None if there's nothing to fit on."""
    import json
    from datetime import datetime, timezone
    from hub.cache import HubCache
    row = db.get(HubCache, FROZEN_KEY)
    if row is not None:
        return json.loads(row.payload)
    payload = (fit or _fit_frozen)(db)
    if not payload or not (payload.get("share") or payload.get("vol")):
        return None
    payload["fitted_at"] = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    db.merge(HubCache(key=FROZEN_KEY, payload=json.dumps(payload), computed_at=datetime.now(timezone.utc)))
    db.commit()
    return payload


def _fit_frozen(db) -> dict:
    from sqlalchemy import func
    from analysis import nfl_absence_study as study
    from football.models import NFLGame
    team_games, pos = study.load(db)
    team_rows, rec_rows = study.frame(team_games, pos)
    if not rec_rows:
        return {}
    through = db.query(func.max(NFLGame.game_date)).filter(NFLGame.home_score.isnot(None)).scalar()
    return {**study.latest_effects(team_rows, rec_rows),
            "seasons": sorted({r["season"] for r in rec_rows}),
            "games_through": through.isoformat() if through else None}


def shadow(db, player_id: str, team_abbr: Optional[str], game_id: int, market: str, opponent_id: int,
           is_home: bool, effects: Optional[dict]) -> Optional[dict]:
    """
    Off and tiered projections for one live NFL player-market, from the same
    engine call with only the tiered step switched, or None outside the slice
    (no WR1/WR2/TE1/RB1 teammate Out/Doubtful on the live report).
    """
    from dataclasses import replace
    from football.models import NFLGame
    from football.projection_engine import DEFAULT_CONFIG, project_nfl_player_stat
    if market not in SHADOW_MARKETS or not effects:
        return None
    game = db.get(NFLGame, game_id)
    if game is None:
        return None
    _, absent, _ = boost(db, str(player_id), team_abbr, game, as_of=None, effects=effects)
    if not absent:
        return None
    col = SHADOW_MARKETS[market]
    off = project_nfl_player_stat(db, str(player_id), opponent_id, col, bool(is_home), config=DEFAULT_CONFIG)
    token = _SHADOW_EFFECTS.set(effects)
    try:
        on = project_nfl_player_stat(db, str(player_id), opponent_id, col, bool(is_home),
                                     config=replace(DEFAULT_CONFIG, redistribution_mode="tiered", w_redistribution=1.0))
    finally:
        _SHADOW_EFFECTS.reset(token)
    if not off or not on:
        return None
    return {"off": [round(off["projected"], 4), round(off["sd"], 4)],
            "on": [round(on["projected"], 4), round(on["sd"], 4)],
            "factor": on.get("redistribution_factor"), "recent_avg": off.get("recent_avg"),
            "fitted_at": effects.get("fitted_at"),
            "phase": "new" if any(a["phase"] == "new" for a in absent) else "ongoing",
            "absent": [{"tier": a["tier"], "phase": a["phase"], "status": a["status"], "name": a["name"]}
                       for a in absent]}
