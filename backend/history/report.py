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


def _label(league, week, first, last):
    """NFL: "Week 5". Elsewhere weeks are Monday-Sunday: "Oct 6 - Oct 12"."""
    if league == "nfl" or first is None:
        return f"Week {week}"
    fmt = lambda d: f"{d:%b} {d.day}"  # noqa: E731
    return fmt(first) if first == last else f"{fmt(first)} - {fmt(last)}"


def weeks(db: Session, league: str = "nfl") -> List[dict]:
    rows = (db.query(S.season, S.week, S.kind, func.count(S.id), func.count(S.settled_at),
                     func.min(S.game_date), func.max(S.game_date))
            .filter(S.league == league, S.week.isnot(None))
            .group_by(S.season, S.week, S.kind).all())
    out = {}
    for season, week, kind, n, settled, first, last in rows:
        w = out.setdefault((season, week), {"season": season, "week": week, "live": 0,
                                            "reconstructed": 0, "settled": 0, "first": first, "last": last})
        w[kind] = w.get(kind, 0) + n
        w["settled"] += settled
        w["first"] = min(x for x in (w["first"], first) if x is not None) if (w["first"] or first) else None
        w["last"] = max(x for x in (w["last"], last) if x is not None) if (w["last"] or last) else None
    for w in out.values():
        w["label"] = _label(league, w["week"], w["first"], w["last"])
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
        "kind": s.kind, "run": s.run, "top_pick": bool(getattr(s, "top_pick", False)),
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


POSITION_ORDER = {"QB": 0, "RB": 1, "FB": 1, "WR": 2, "TE": 3,
                  # NHL: forwards, defence, goalie. MLB: batters, then the pitcher.
                  "C": 0, "L": 0, "R": 0, "LW": 0, "RW": 0, "D": 1, "G": 2, "P": 5, "SP": 5, "RP": 5}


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
    elif league == "nba" and by:
        from basketball.models import Game, Team
        abbr = {t.id: t.abbreviation for t in db.query(Team)}
        for g in db.query(Game).filter(Game.id.in_(list(by))):
            scores[g.id] = (abbr.get(g.away_team_id), g.away_team_score, abbr.get(g.home_team_id), g.home_team_score, None)
    elif by:
        from gamelines.models import LeagueGame, LeagueTeam
        abbr = {t.id: t.abbr for t in db.query(LeagueTeam).filter(LeagueTeam.league == league)}
        for g in db.query(LeagueGame).filter(LeagueGame.id.in_(list(by))):
            scores[g.id] = (abbr.get(g.away_team_id), g.away_score, abbr.get(g.home_team_id), g.home_score, None)
    out = []
    for gid, rs in by.items():
        first = rs[0]
        graded = [r for r in rs if r["hit"] is not None]
        away, a_sc, home, h_sc, kick = scores.get(gid, (None, None, None, None, None))
        settled = sum(1 for r in rs if r["settled"])
        out.append({"game_id": gid, "matchup": first["matchup"], "game_date": first["game_date"],
                    # Played and graded - the page leads with these and keeps
                    # the rest of the week's games behind a toggle.
                    "final": a_sc is not None and h_sc is not None or settled > 0, "settled": settled,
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
    days = [r["game_date"] for r in rows if r["game_date"]]
    label = _label(league, week, min(days) if days else None, max(days) if days else None)
    return {"league": league, "season": season, "week": week, "label": label,
            "kinds": sorted({r["kind"] for r in rows}),
            "games": games, "rows": rows, "scorecard": scorecard(rows), "season_scorecard": scorecard(season_rows),
            "small_n": SMALL_N}


# --- the regular-user view (item 23e) -------------------------------------------------------
#
# One question: "How did the model do this week?" One card per player, grouped
# by game, each stat a chip (hit / missed / didn't play). Leads with the Top
# Picks we featured at the time; everything else behind "Show all players".
# No acronyms, no internal counts - the technical scorecard is admin-only
# (/admin/metrics/history/week).

WEEK_SMALL_N = 10     # below this a week's hit count isn't headlined


def _outcome(r) -> str:
    if r["dnp"]:
        return "dnp"
    if r["actual"] is None:
        return "pending"
    if r["line"] is not None and r["actual"] == r["line"]:
        return "push"
    return "hit" if r["hit"] else "miss"


def _tally(chips) -> dict:
    graded = [c for c in chips if c["outcome"] in ("hit", "miss")]
    n = len(graded)
    return {"hits": sum(1 for c in graded if c["outcome"] == "hit"), "n": n, "small": n < WEEK_SMALL_N}


def public_week(db: Session, league: str, season: int, week: int) -> dict:
    from core.top_picks import calibrated
    full = week_report(db, league, season, week)
    rows = full["rows"]
    featured = any(r["top_pick"] for r in rows)
    games = {g["game_id"]: {**{k: g[k] for k in ("game_id", "matchup", "game_date", "kickoff_at", "away_abbr",
                                                "home_abbr", "away_score", "home_score", "final")},
                           "players": {}} for g in full["games"]}
    all_chips = []
    for r in rows:
        chance = None if r["p_side"] is None else round(calibrated(r["p_side"]))
        # Before Top Picks were flagged, "our strongest calls" stand in -
        # labelled as such, never called Top Picks.
        strong = r["top_pick"] if featured else (chance is not None and chance >= 60)
        chip = {"market": r["market"], "outcome": _outcome(r), "expected": r["projected"], "actual": r["actual"],
                "line": r["line"], "side": r["side"], "chance": chance, "top": bool(strong)}
        all_chips.append(chip)
        g = games.get(r["game_id"])
        if g is None:
            continue
        p = g["players"].setdefault(r["player_id"], {"player_id": r["player_id"], "name": r["player_name"],
                                                      "team_abbr": r["team_abbr"], "position": r["position"],
                                                      "top": False, "chips": []})
        p["chips"].append(chip)
        p["top"] = p["top"] or chip["top"]
    out_games = []
    for g in games.values():
        players = list(g.pop("players").values())
        if players:
            out_games.append({**g, "players": players})
    final = sum(1 for g in out_games if g["final"])
    return {
        "league": league, "season": season, "week": week, "label": full["label"],
        "reconstructed": "reconstructed" in full["kinds"],
        "top_label": "Top Picks" if featured else "Our strongest calls",
        "status": {"games": len(out_games), "final": final, "in_progress": len(out_games) - final},
        "summary": {"top": _tally([c for c in all_chips if c["top"]]), "all": _tally(all_chips)},
        "games": out_games,
    }
