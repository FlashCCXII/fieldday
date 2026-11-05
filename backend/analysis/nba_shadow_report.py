#!/usr/bin/env python3
"""
NBA phase D2 shadow test (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered 5 Nov
2026): the calibrated teammates-out boost, scored on games played after its
minutes model was frozen.

    python analysis/nba_shadow_report.py           # status: counts and power only (blind)
    python analysis/nba_shadow_report.py --judge   # the judgement; refuses until it's due

Fixed before any data (the plan):
  data      the LAST live snapshot before tip-off per player, game and market,
            kept only if it carries a calibrated shadow (a rotation teammate
            newly Out on the live feed) and the game tipped off after the freeze
  markets   PTS (primary); REB, AST (secondary)
  rule      as test A: the 97.5% lower bound of the PTS MAE improvement
            (team-game cluster bootstrap) above 0, AND calibration not worse
            by more than 1 point
  when      once, at 150 slice team-games. If the smallest detectable effect
            is then above 0.10 PTS it's underpowered, nothing else is shown,
            and the test runs on to 300, where it's final.
"""
import argparse
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

KEY = "shadow_calibrated"
PRIMARY = "pts"
STAGES = ((1, 150), (2, 300))
MDE_LIMIT = 0.10
SETTLE_DAYS = 2


def due(kickoffs, settled_through, needed):
    """The Nth slice team-game's tip-off, once it's been settled. None until then."""
    if len(kickoffs) < needed:
        return None
    at = kickoffs[needed - 1]
    return at if settled_through is not None and settled_through >= at else None


def _results(cut):
    from analysis import nfl_tiered_test as tt
    return {m: {"all": tt.evaluate(rs)} for m, rs in sorted(cut.items())}


def judge(rows_by_market, kickoffs, settled_through):
    """None (not due), {"stage", "at", "underpowered"} or {"stage", "at", "results"}."""
    from analysis import nfl_shadow_report as nsr
    from analysis import nfl_tiered_test as tt
    (s1, n1), (s2, n2) = STAGES
    at1 = due(kickoffs, settled_through, n1)
    if at1 is None:
        return None
    cut1 = nsr._cut(rows_by_market, at1)
    mde1 = tt.evaluate(cut1.get(PRIMARY, [])).get("mde")
    if mde1 is not None and mde1 <= MDE_LIMIT:
        return {"stage": s1, "at": at1, "results": _results(cut1)}
    at2 = due(kickoffs, settled_through, n2)
    if at2 is None:
        return {"stage": s1, "at": at1, "underpowered": mde1}
    return {"stage": s2, "at": at2, "results": _results(nsr._cut(rows_by_market, at2))}


def status(rows_by_market, kickoffs, settled_through, frozen) -> str:
    from analysis import nfl_shadow_report as nsr
    w = frozen.get("weights", {})
    L = ["## NBA shadow test (D2) - status (blind)",
         f"Frozen {frozen.get('fitted_at', '?')} on seasons {frozen.get('seasons', '?')} "
         f"(games through {frozen.get('games_through', '?')}). Weights: "
         + ", ".join(f"{k.upper()} {v}" for k, v in w.items()) + ".", ""]
    p = nsr.power_only(rows_by_market.get(PRIMARY, []))
    L.append(f"Slice team-games so far (PTS): **{len(kickoffs)}**, {p['n']} player-games.")
    for m, rows in sorted(rows_by_market.items()):
        if m != PRIMARY:
            L.append(f"- {m.upper()}: {len(rows)} player-games")
    L.append(f"Smallest detectable effect right now: {p['mde']:.3f} PTS (needs <= {MDE_LIMIT} at judgement)."
             if p["mde"] is not None else "Smallest detectable effect: not enough rows yet.")
    for stage, needed in STAGES:
        at = due(kickoffs, settled_through, needed)
        L.append(f"Stage {stage} ({needed} team-games): "
                 + ("**due - run with --judge**" if at else f"not due ({len(kickoffs)}/{needed})"))
    return "\n".join(L) + "\n"


def verdict(j, frozen) -> str:
    from analysis import nfl_tiered_test as tt
    head = (f"## NBA shadow test (D2) - JUDGEMENT, stage {j['stage']} (team-games through {j['at'].isoformat()})\n"
            f"Frozen {frozen.get('fitted_at', '?')}. Prospective: every game tipped off after the freeze.\n")
    if "underpowered" in j:
        return head + (f"\n**Underpowered:** smallest detectable effect {j['underpowered']:.3f} PTS > {MDE_LIMIT}. "
                       f"Per the plan nothing else is shown; the test continues to {STAGES[1][1]} team-games.\n")
    primary = j["results"].get(PRIMARY, {}).get("all", {})
    note = (f"\nStill underpowered at the final stage (smallest detectable {primary['mde']:.3f} > {MDE_LIMIT}): "
            "a fail here is not evidence of no effect.\n"
            if j["stage"] == STAGES[-1][0] and primary.get("mde") and primary["mde"] > MDE_LIMIT else "")
    return head + table(j["results"]) + note


def table(results) -> str:
    from analysis import nfl_tiered_test as tt
    f = lambda v, d=3: "-" if v is None else f"{v:.{d}f}"  # noqa: E731
    L = ["", "| market | rows | team-games | MAE off -> calibrated | improvement | 95% CI | smallest detectable | "
             "bias off -> calibrated | calErr off -> calibrated | decision |", "|---|---|---|---|---|---|---|---|---|---|"]
    for m, by in results.items():
        r = by["all"]
        if not r.get("n"):
            L.append(f"| {m.upper()} | 0 | | | | | | | | |")
            continue
        L.append(f"| {m.upper()}{' (primary)' if m == PRIMARY else ''} | {r['n']:,} | {r['clusters']:,} | "
                 f"{f(r['mae_off'])} -> {f(r['mae_on'])} | {f(r['gain'], 4)} | [{f(r['lo95'], 4)}, {f(r['hi95'], 4)}] | "
                 f"{f(r.get('mde'))} | {f(r['bias_off'], 2)} -> {f(r['bias_on'], 2)} | "
                 f"{f(r['cal_off'], 2)} -> {f(r['cal_on'], 2)} | {tt.decide(r) if m == PRIMARY else '(secondary)'} |")
    return "\n".join(L) + "\n"


def load(db):
    import json
    from analysis import nfl_shadow_report as nsr
    from basketball import shadow
    from history.models import ProjectionSnapshot as P
    from hub.cache import HubCache
    row = db.get(HubCache, shadow.FROZEN_KEY)
    if row is None:
        return None, {}
    frozen = json.loads(row.payload)
    fitted = datetime.fromisoformat(frozen["fitted_at"]) if frozen.get("fitted_at") else None
    snaps = db.query(P).filter(P.league == "nba", P.kind == "live", P.market.in_(list(shadow.SHADOW_MARKETS))).all()
    return frozen, nsr.rows_from(snaps, fitted, key=KEY)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--judge", action="store_true", help="the pre-registered judgement (only once it's due)")
    args = ap.parse_args(argv)
    from analysis import nfl_shadow_report as nsr
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        frozen, rows = load(db)
        if frozen is None:
            text = "## NBA shadow test (D2)\nNot started: nothing frozen yet (the next NBA snapshot run does it).\n"
        else:
            kickoffs = nsr.team_game_kickoffs(rows.get(PRIMARY, []))
            settled = datetime.utcnow() - timedelta(days=SETTLE_DAYS)
            text = status(rows, kickoffs, settled, frozen)
            if args.judge:
                j = judge(rows, kickoffs, settled)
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
