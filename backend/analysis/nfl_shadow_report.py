#!/usr/bin/env python3
"""
NFL prospective shadow test (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered
5 Nov 2026): the tiered teammates-out model, scored on games played after its
coefficients were frozen.

    python analysis/nfl_shadow_report.py           # status: counts and power only (blind)
    python analysis/nfl_shadow_report.py --judge   # the judgement; refuses until it's due

Fixed before any data (the plan):
  data      the LAST live snapshot before kickoff per player, game and market
            (history/archive.py), kept only if it carries a shadow projection
            (a WR1/WR2/TE1/RB1 teammate Out/Doubtful on the live report) and
            the game kicked off after the freeze
  markets   RECEPTIONS (primary); RECEIVING_YARDS, TARGETS (secondary)
  rule      the same as test A (analysis/nfl_tiered_test.py): ship only if
            the 97.5% lower bound of the receptions MAE improvement
            (team-game cluster bootstrap) is above 0 AND calibration error
            isn't worse by more than 1 point
  when      once: at the end of the 2026 regular season or at 120 slice
            team-games, whichever is LATER. If the smallest detectable effect
            is then above 0.04 receptions it's underpowered, nothing else is
            shown, and the test continues to 240 team-games (2027).

The status mode never shows off-vs-tiered errors: looking early and deciding
on what you see is the optional stopping the plan rules out.
"""
import argparse
import os
import sys
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PRIMARY = "RECEPTIONS"
STAGES = ((1, 120), (2, 240))      # (stage, team-games needed)
MDE_LIMIT = 0.04
SEASON, LAST_REGULAR_WEEK = 2026, 18
SETTLE_DAYS = 2


def last_pregame(snaps):
    """The last snapshot generated before kickoff per (game, player, market)."""
    best = {}
    for s in snaps:
        if s.kickoff_at is None or s.generated_at is None or s.generated_at >= s.kickoff_at:
            continue
        k = (s.game_id, s.player_id, s.market)
        if k not in best or s.generated_at > best[k].generated_at:
            best[k] = s
    return list(best.values())


def rows_from(snaps, fitted_at, key="shadow_tiered"):
    """-> {market: [row]} in test A's row format, slice and settled rows only."""
    from analysis import nfl_tiered_test as tt
    out = defaultdict(list)
    for s in last_pregame(snaps):
        sh = (s.adjustments or {}).get(key)
        if not sh or s.actual is None or s.dnp:
            continue
        if fitted_at and s.kickoff_at <= fitted_at:
            continue                         # not prospective
        out[s.market].append({"cluster": (s.team_abbr, s.game_id), "phase": sh.get("phase", "ongoing"),
                              "actual": float(s.actual), "off": tuple(sh["off"]), "on": tuple(sh["on"]),
                              "kickoff": s.kickoff_at})
    return tt._trim(out)


def team_game_kickoffs(rows):
    """Kickoff of each slice team-game in the primary market, in order."""
    first = {}
    for r in rows:
        first[r["cluster"]] = min(first.get(r["cluster"], r["kickoff"]), r["kickoff"])
    return sorted(first.values())


def due(kickoffs, season_end, settled_through, stage_needed):
    """
    When this stage is judged: the later of the regular season's end and the
    kickoff of its Nth team-game. None until both have happened and been settled.
    """
    if len(kickoffs) < stage_needed or season_end is None:
        return None
    at = max(season_end, kickoffs[stage_needed - 1])
    return at if settled_through is not None and settled_through >= at else None


def _cut(rows_by_market, at):
    return {m: [r for r in rows if r["kickoff"] <= at] for m, rows in rows_by_market.items()}


def _results(cut):
    from analysis import nfl_tiered_test as tt
    return {m: {"all": tt.evaluate(rs),
                "game 1": tt.evaluate([r for r in rs if r["phase"] == "new"]),
                "game 2+": tt.evaluate([r for r in rs if r["phase"] == "ongoing"])} for m, rs in cut.items()}


def judge(rows_by_market, kickoffs, season_end, settled_through):
    """
    -> None (not due), {"stage", "at", "underpowered"} (stage 1 too weak to
    judge, stage 2 not due; nothing else revealed), or {"stage", "at", "results"}.
    """
    from analysis import nfl_tiered_test as tt
    (s1, n1), (s2, n2) = STAGES
    at1 = due(kickoffs, season_end, settled_through, n1)
    if at1 is None:
        return None
    cut1 = _cut(rows_by_market, at1)
    mde1 = tt.evaluate(cut1.get(PRIMARY, [])).get("mde")
    if mde1 is not None and mde1 <= MDE_LIMIT:
        return {"stage": s1, "at": at1, "results": _results(cut1)}
    at2 = due(kickoffs, season_end, settled_through, n2)
    if at2 is None:
        return {"stage": s1, "at": at1, "underpowered": mde1}
    return {"stage": s2, "at": at2, "results": _results(_cut(rows_by_market, at2))}


def power_only(rows):
    """Smallest detectable effect from the cluster bootstrap. The gain's sign is never returned."""
    from analysis import nfl_tiered_test as tt
    res = tt.evaluate(rows)
    return {"n": res.get("n", 0), "clusters": res.get("clusters", 0), "mde": res.get("mde")}


def status(rows_by_market, kickoffs, season_end, settled_through, frozen) -> str:
    L = ["## NFL shadow test - status (blind)",
         f"Coefficients frozen {frozen.get('fitted_at', '?')} on seasons {frozen.get('seasons', '?')} "
         f"(games through {frozen.get('games_through', '?')}).", ""]
    p = power_only(rows_by_market.get(PRIMARY, []))
    L.append(f"Slice team-games so far ({PRIMARY}): **{len(kickoffs)}**, {p['n']} player-games.")
    for m, rows in sorted(rows_by_market.items()):
        if m != PRIMARY:
            L.append(f"- {m}: {len(rows)} player-games")
    L.append(f"Smallest detectable effect right now: {p['mde']:.3f} receptions (needs <= {MDE_LIMIT} at judgement)."
             if p["mde"] is not None else "Smallest detectable effect: not enough rows yet.")
    end = season_end.date().isoformat() if season_end else "unknown"
    for stage, needed in STAGES:
        at = due(kickoffs, season_end, settled_through, needed)
        L.append(f"Stage {stage} ({needed} team-games, not before the regular season ends {end}): "
                 + ("**due - run with --judge**" if at else f"not due ({len(kickoffs)}/{needed})"))
    return "\n".join(L) + "\n"


def verdict(j, frozen) -> str:
    from analysis import nfl_tiered_test as tt
    head = (f"## NFL shadow test - JUDGEMENT, stage {j['stage']} (team-games through {j['at'].isoformat()})\n"
            f"Frozen coefficients from {frozen.get('fitted_at', '?')}. Prospective: every game kicked off after the freeze.\n")
    if "underpowered" in j:
        return head + (f"\n**Underpowered:** smallest detectable effect {j['underpowered']:.3f} receptions > {MDE_LIMIT}. "
                       f"Per the plan nothing else is shown; the test continues to {STAGES[1][1]} team-games (2027).\n")
    primary = j["results"].get(PRIMARY, {}).get("all", {})
    note = (f"\nStill underpowered at the final stage (smallest detectable {primary['mde']:.3f} > {MDE_LIMIT}): "
            "a fail here is not evidence of no effect.\n"
            if j["stage"] == STAGES[-1][0] and primary.get("mde") and primary["mde"] > MDE_LIMIT else "")
    return head + tt.report(j["results"], frozen.get("seasons", [])).split("\n", 3)[3] + note


def season_bounds(db, now=None):
    """(the day after the last 2026 regular-season game, the time through which games are settled)."""
    from datetime import time, timedelta
    from sqlalchemy import func
    from football.models import NFLGame
    last = db.query(func.max(NFLGame.game_date)).filter(NFLGame.season == SEASON,
                                                        NFLGame.week <= LAST_REGULAR_WEEK).scalar()
    end = datetime.combine(last + timedelta(days=1), time.min) if last else None
    # The archive settles finished games within a day (history.archive fill, daily runs).
    now = now or datetime.utcnow()
    return end, now - timedelta(days=SETTLE_DAYS)


def load(db):
    from football import tiered
    from history.models import ProjectionSnapshot as P
    from hub.cache import HubCache
    import json
    row = db.get(HubCache, tiered.FROZEN_KEY)
    if row is None:
        return None, {}
    frozen = json.loads(row.payload)
    fitted = datetime.fromisoformat(frozen["fitted_at"]) if frozen.get("fitted_at") else None
    snaps = db.query(P).filter(P.league == "nfl", P.kind == "live", P.market.in_(list(tiered.SHADOW_MARKETS))).all()
    return frozen, rows_from(snaps, fitted)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--judge", action="store_true", help="the pre-registered judgement (only once it's due)")
    args = ap.parse_args(argv)
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        frozen, rows = load(db)
        if frozen is None:
            text = "## NFL shadow test\nNot started: no frozen coefficients yet (the next NFL snapshot run creates them).\n"
        else:
            kickoffs = team_game_kickoffs(rows.get(PRIMARY, []))
            end, settled = season_bounds(db)
            text = status(rows, kickoffs, end, settled, frozen)
            if args.judge:
                j = judge(rows, kickoffs, end, settled)
                text = verdict(j, frozen) if j else text + "\nNot due yet - nothing judged.\n"
    finally:
        db.close()
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
