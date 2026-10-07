"""
Reading the archive back: one week's projections next to what happened, and a
scorecard (item 18).

Which snapshot represents a projection: the LAST live one generated before
kickoff; a reconstructed one only when no live one exists. Scored rows exclude
DNPs. Every number carries its sample size, and anything under SMALL_N is
flagged rather than headlined - the leaderboard's small-sample rule.
"""
import statistics
from collections import defaultdict
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from history.models import ProjectionSnapshot as S

SMALL_N = 30
# The boom/bust range is projected -/+ 1 sd, so ~68% of actuals should land in it.
RANGE_NOMINAL = 68.3
BUCKETS = [(50, 60), (60, 70), (70, 80), (80, 90), (90, 101)]


def weeks(db: Session, league: str = "nfl") -> List[dict]:
    rows = (db.query(S.season, S.week, S.kind, func.count(S.id), func.count(S.settled_at))
            .filter(S.league == league, S.week.isnot(None))
            .group_by(S.season, S.week, S.kind).all())
    out = {}
    for season, week, kind, n, settled in rows:
        w = out.setdefault((season, week), {"season": season, "week": week, "live": 0,
                                            "reconstructed": 0, "settled": 0})
        w[kind] = w.get(kind, 0) + n
        w["settled"] += settled
    return sorted(out.values(), key=lambda w: (w["season"], w["week"]), reverse=True)


def _pick(snaps: List[S]) -> Optional[S]:
    live = [s for s in snaps if s.kind == "live" and (s.kickoff_at is None or s.generated_at < s.kickoff_at)]
    if live:
        return max(live, key=lambda s: s.generated_at)
    rec = [s for s in snaps if s.kind == "reconstructed"]
    return max(rec, key=lambda s: s.generated_at) if rec else None


def _row(s: S) -> dict:
    side = None if s.p_over is None else ("OVER" if s.p_over >= 50 else "UNDER")
    p_side = None if s.p_over is None else max(s.p_over, 100 - s.p_over)
    hit = None
    if s.actual is not None and s.line is not None and side and s.actual != s.line:
        hit = (s.actual > s.line) if side == "OVER" else (s.actual < s.line)
    return {
        "id": s.id, "game_id": s.game_id, "matchup": s.matchup, "game_date": s.game_date,
        "kickoff_at": s.kickoff_at.isoformat() + "Z" if s.kickoff_at else None,
        "is_home": s.is_home, "depth_rank": s.depth_rank,
        "player_id": s.player_id, "player_name": s.player_name, "position": s.position,
        "team_abbr": s.team_abbr, "opponent_abbr": s.opponent_abbr, "market": s.market,
        "projected": round(s.projected, 1), "lower": s.lower, "upper": s.upper,
        "line": s.line, "line_source": s.line_source, "p_over": s.p_over,
        "side": side, "p_side": p_side, "consistency": s.consistency,
        "adjustments": s.adjustments or {}, "model_version": s.model_version,
        "generated_at": s.generated_at.isoformat() + "Z" if s.generated_at else None,
        "kind": s.kind, "run": s.run,
        "actual": s.actual, "dnp": bool(s.dnp), "settled": s.settled_at is not None,
        "diff": None if s.actual is None else round(s.actual - s.projected, 1),
        "hit": hit,
        "in_range": (None if s.actual is None or s.lower is None or s.upper is None
                     else s.lower <= s.actual <= s.upper),
    }


def _chosen(db: Session, league: str, season: int, week: Optional[int] = None, through: Optional[int] = None):
    q = db.query(S).filter(S.league == league, S.season == season)
    if week is not None:
        q = q.filter(S.week == week)
    elif through is not None:
        q = q.filter(S.week <= through)
    groups = defaultdict(list)
    for s in q:
        groups[(s.game_id, s.player_id, s.market)].append(s)
    return [r for r in (_pick(v) for v in groups.values()) if r is not None]


def _stats(rows):
    n = len(rows)
    if not n:
        return {"n": 0, "small": True}
    errs = [r["projected"] - r["actual"] for r in rows]
    graded = [r for r in rows if r["hit"] is not None]
    return {"n": n, "small": n < SMALL_N,
            "mae": round(statistics.mean(abs(e) for e in errs), 2),
            "bias": round(statistics.mean(errs), 2),
            "hit_rate": round(100 * sum(r["hit"] for r in graded) / len(graded), 1) if graded else None,
            "graded": len(graded)}


def scorecard(rows: List[dict]) -> dict:
    scored = [r for r in rows if r["actual"] is not None and not r["dnp"]]
    by = lambda key: {k: _stats(v) for k, v in sorted(_group(scored, key).items())}  # noqa: E731
    ranged = [r for r in scored if r["in_range"] is not None]
    calib = []
    for lo, hi in BUCKETS:
        b = [r for r in scored if r["hit"] is not None and r["p_side"] is not None and lo <= r["p_side"] < hi]
        calib.append({"bucket": f"{lo}-{min(hi, 100)}%", "n": len(b), "small": len(b) < SMALL_N,
                      "expected": round(statistics.mean(r["p_side"] for r in b), 1) if b else None,
                      "hit_rate": round(100 * sum(r["hit"] for r in b) / len(b), 1) if b else None})
    return {
        "overall": _stats(scored),
        "dnp": sum(1 for r in rows if r["dnp"]),
        "pending": sum(1 for r in rows if not r["settled"]),
        "by_market": by("market"),
        "by_position": by("position"),
        "by_consistency": by("consistency"),
        "range": {"n": len(ranged), "nominal": RANGE_NOMINAL, "small": len(ranged) < SMALL_N,
                  "coverage": round(100 * sum(r["in_range"] for r in ranged) / len(ranged), 1) if ranged else None},
        "calibration": calib,
        "reconstructed": sum(1 for r in rows if r["kind"] == "reconstructed"),
    }


def _group(rows, key):
    out = defaultdict(list)
    for r in rows:
        out[r[key] or "—"].append(r)
    return out


POSITION_ORDER = {"QB": 0, "RB": 1, "FB": 1, "WR": 2, "TE": 3}


def _games(db: Session, league: str, rows: List[dict]) -> List[dict]:
    """The week's games in the order they were played, each with its score
    and how its projections did."""
    by = defaultdict(list)
    for r in rows:
        by[r["game_id"]].append(r)
    scores = {}
    if league == "nfl" and by:
        from football.models import NFLGame
        for g in db.query(NFLGame).filter(NFLGame.id.in_(list(by))):
            scores[g.id] = (g.away_team_abbr, g.away_score, g.home_team_abbr, g.home_score, g.kickoff_time)
    out = []
    for gid, rs in by.items():
        first = rs[0]
        graded = [r for r in rs if r["hit"] is not None]
        away, a_sc, home, h_sc, kick = scores.get(gid, (None, None, None, None, None))
        out.append({"game_id": gid, "matchup": first["matchup"], "game_date": first["game_date"],
                    "kickoff_at": first["kickoff_at"], "kickoff_time": kick,
                    "away_abbr": away, "home_abbr": home, "away_score": a_sc, "home_score": h_sc,
                    "projections": len(rs), "graded": len(graded), "hits": sum(1 for r in graded if r["hit"]),
                    "reconstructed": any(r["kind"] == "reconstructed" for r in rs)})
    return sorted(out, key=lambda g: (str(g["game_date"]), g["kickoff_at"] or g["kickoff_time"] or "", g["game_id"]))


def week_report(db: Session, league: str, season: int, week: int) -> dict:
    chosen = [_row(s) for s in _chosen(db, league, season, week)]
    games = _games(db, league, chosen)
    order = {g["game_id"]: i for i, g in enumerate(games)}
    # Kickoff order, then away side before home, then a depth chart:
    # QB, RB, WR, TE by rank - the way the games were played and read.
    rows = sorted(chosen, key=lambda r: (order.get(r["game_id"], 99), bool(r["is_home"]),
                                         POSITION_ORDER.get((r["position"] or "").upper(), 9),
                                         r["depth_rank"] or 99, r["player_name"] or "", r["market"]))
    season_rows = [_row(s) for s in _chosen(db, league, season, through=week)]
    return {"league": league, "season": season, "week": week,
            "kinds": sorted({r["kind"] for r in rows}),
            "games": games, "rows": rows, "scorecard": scorecard(rows), "season_scorecard": scorecard(season_rows),
            "small_n": SMALL_N}
