#!/usr/bin/env python3
"""
Phase 2 test A (docs/ABSENCE-ANALYSIS-PLAN.md): the "tiered" share x volume
model inside the real projection engine, on pre-game designations.

    python analysis/nfl_absence_study.py --no-pbp --write   # per-season coefficients first
    python analysis/nfl_tiered_test.py --games 12000

Fixed before running (the plan):
  config    one: redistribution_mode="tiered", w_redistribution=1.0, vs off
  slice     player-games where a WR1/WR2/TE1/RB1 teammate is designated Out
            or Doubtful before the game; game 1 vs 2+ also reported
  markets   RECEPTIONS (primary); RECEIVING_YARDS, TARGETS (secondary)
  rule      ship only if the 97.5% lower bound of the receptions MAE
            improvement (team-game cluster bootstrap) is above 0 AND the
            calibration error on the slice isn't worse by more than 1 point
Only seasons with a coefficient set trained on EARLIER seasons are scored.
"""
import argparse
import os
import random
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BOOT = 2000
MARKETS = (("RECEPTIONS", "receptions"), ("RECEIVING_YARDS", "receiving_yards"), ("TARGETS", "targets"))
LINE_OFFSETS = (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5)
MIN_PROJECTION = 0.25
CAL_TOLERANCE = 1.0


def configs():
    from football.projection_engine import NFLProjectionConfig
    return (NFLProjectionConfig(redistribution_mode="tiered", track_teammates=True),
            NFLProjectionConfig(redistribution_mode="tiered", w_redistribution=1.0, track_teammates=True))


def collect(db, samples, project=None, scored_seasons=None):
    """-> {market: [row]} for slice player-games only."""
    from football import tiered
    from football.projection_engine import project_nfl_player_stat
    project = project or project_nfl_player_stat
    off, on = configs()
    out = defaultdict(list)
    for stat_row, game, opponent_id in samples:
        if scored_seasons is not None and str(game.season) not in scored_seasons:
            continue
        team = getattr(stat_row, "team_abbr", None)
        _, absent, _ = tiered.boost(db, stat_row.player_id, team, game, as_of=game.game_date)
        if not absent:
            continue                          # not in the pre-registered slice
        ph = "new" if any(a["phase"] == "new" for a in absent) else "ongoing"
        for market, col in MARKETS:
            r0 = project(db, stat_row.player_id, opponent_id, col, bool(stat_row.is_home), as_of=game.game_date, config=off)
            if r0 is None or r0["recent_avg"] <= 0:
                continue
            r1 = project(db, stat_row.player_id, opponent_id, col, bool(stat_row.is_home), as_of=game.game_date, config=on)
            if r1 is None:
                continue
            out[market].append({"cluster": (team, game.id), "phase": ph, "actual": float(getattr(stat_row, col, 0) or 0),
                                "off": (r0["projected"], r0["sd"]), "on": (r1["projected"], r1["sd"])})
    # Same rule as analysis/backtest.py: drop projections too small to say anything.
    for market, rows in out.items():
        if rows:
            med = sorted(r["off"][0] for r in rows)[len(rows) // 2]
            out[market] = [r for r in rows if r["off"][0] >= med * MIN_PROJECTION]
    return out


def cal_error(rows, which):
    from core.projection_math import over_probability
    cal = defaultdict(lambda: [0, 0])
    for r in rows:
        proj, sd = r[which]
        for off in LINE_OFFSETS:
            line = round((proj + off * sd) * 2) / 2
            if line <= 0:
                continue
            b = min(9, max(0, int(over_probability(proj, sd, line, skewed=True) * 10)))
            cal[b][0] += 1
            cal[b][1] += r["actual"] > line
    n = sum(v[0] for v in cal.values())
    return sum(abs(v[1] / v[0] * 100 - (b * 10 + 5)) * v[0] for b, v in cal.items() if v[0]) / max(1, n)


def evaluate(rows, seed=0):
    if not rows:
        return {"n": 0}
    by = defaultdict(list)
    for r in rows:
        by[r["cluster"]].append(abs(r["actual"] - r["off"][0]) - abs(r["actual"] - r["on"][0]))
    clusters = list(by.values())
    rng = random.Random(seed)
    boots = []
    for _ in range(BOOT):
        tot = cnt = 0.0
        for _ in clusters:
            c = clusters[rng.randrange(len(clusters))]
            tot += sum(c)
            cnt += len(c)
        boots.append(tot / cnt)
    boots.sort()
    gains = [d for c in clusters for d in c]
    return {"n": len(rows), "clusters": len(clusters),
            "mae_off": sum(abs(r["actual"] - r["off"][0]) for r in rows) / len(rows),
            "mae_on": sum(abs(r["actual"] - r["on"][0]) for r in rows) / len(rows),
            "bias_off": sum(r["off"][0] - r["actual"] for r in rows) / len(rows),
            "bias_on": sum(r["on"][0] - r["actual"] for r in rows) / len(rows),
            "gain": sum(gains) / len(gains), "lo95": boots[int(0.025 * (BOOT - 1))], "hi95": boots[int(0.975 * (BOOT - 1))],
            "cal_off": cal_error(rows, "off"), "cal_on": cal_error(rows, "on")}


def decide(res):
    if not res.get("n"):
        return "no slice games"
    if res["lo95"] > 0 and res["cal_on"] - res["cal_off"] <= CAL_TOLERANCE:
        return "PASSES - may ship"
    if res["lo95"] > 0:
        return "fails (calibration worse by more than 1 point)"
    return "fails (improvement not reliably above 0) - stays off"


def report(results, seasons) -> str:
    f = lambda v, d=3: "-" if v is None else f"{v:.{d}f}"  # noqa: E731
    L = ["## NFL phase 2 test A - tiered share x volume in the engine (docs/ABSENCE-ANALYSIS-PLAN.md)",
         f"Pre-game designations. Seasons scored (coefficients from earlier seasons only): {seasons}.", "",
         "| market | absence game | rows | team-games | MAE off -> on | improvement | 95% CI | bias off -> on | calErr off -> on | decision |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for market, by_phase in results.items():
        for ph, r in by_phase.items():
            if not r.get("n"):
                L.append(f"| {market} | {ph} | 0 | | | | | | | |")
                continue
            primary = market == "RECEPTIONS" and ph == "all"
            L.append(f"| {market} | {ph} | {r['n']:,} | {r['clusters']:,} | {f(r['mae_off'])} -> {f(r['mae_on'])} | "
                     f"{f(r['gain'], 4)} | [{f(r['lo95'], 4)}, {f(r['hi95'], 4)}] | {f(r['bias_off'], 2)} -> {f(r['bias_on'], 2)} | "
                     f"{f(r['cal_off'], 2)} -> {f(r['cal_on'], 2)} | {decide(r) if primary else '(secondary)'} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--games", type=int, default=12000, help="player-games to draw (spread across seasons)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    from analysis.backtest import collect_nfl_samples
    from core import absence
    from database.db_updater import SessionLocal
    by_season = (absence._file().get("nfl_tiered") or {}).get("by_season") or {}
    if not by_season:
        print("No nfl_tiered coefficients - run analysis/nfl_absence_study.py --write first.")
        return 1
    db = SessionLocal()
    try:
        samples = collect_nfl_samples(db, args.games, mode="spread", seed=args.seed)
        rows = collect(db, samples, scored_seasons=set(by_season))
    finally:
        db.close()
    results = {m: {"all": evaluate(rows.get(m, [])),
                   "game 1": evaluate([r for r in rows.get(m, []) if r["phase"] == "new"]),
                   "game 2+": evaluate([r for r in rows.get(m, []) if r["phase"] == "ongoing"])} for m, _ in MARKETS}
    text = report(results, sorted(by_season))
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
