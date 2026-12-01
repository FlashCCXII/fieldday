#!/usr/bin/env python3
"""
Pull toward the line (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered 30 Nov 2026).

    DATABASE_URL=sqlite:////tmp/fieldday.sqlite python analysis/line_pull_test.py

Fixed before running (the plan):
  rows      last live snapshot before kickoff per (league, game, player, market)
            with a posted line, a settled actual, no DNP, sd > 0
  variants  V1  pred = line + w x (projected - line), one w per league
            V2  the same with w per gap bucket (<10%, 10-25%, 25-40%, 40%+ of
                max(line, 1)); w = least squares, clipped to [0, 1]
  folds     Monday-Sunday weeks by kickoff; each week from the 3rd on is scored
            with w fitted on earlier weeks only
  metric    (|a - off| - |a - pred|) / s_market, s from training |a - line|
  rule      95% lower bound > 0 (team-game cluster bootstrap, 2,000) AND
            calibration at the posted line not worse by > 1 point; both pass ->
            V1; MDE > 0.02 = underpowered
"""
import math
import os
import random
import sys
from collections import defaultdict
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BUCKETS = ((0.0, 0.10), (0.10, 0.25), (0.25, 0.40), (0.40, math.inf))
BUCKET_LABELS = ("<10%", "10-25%", "25-40%", "40%+")
MIN_MARKET_ROWS = 20
BOOT = 2000
MDE_LIMIT = 0.02
CAL_TOLERANCE = 1.0
FIRST_SCORED_WEEK = 3


def bucket(proj: float, line: float) -> int:
    g = abs(proj - line) / max(line, 1.0)
    for i, (lo, hi) in enumerate(BUCKETS):
        if lo <= g < hi:
            return i
    return len(BUCKETS) - 1


def week_of(dt):
    d = dt.date() if hasattr(dt, "date") else dt
    return d - timedelta(days=d.weekday())


def load(db):
    """-> [row]: the last pre-kickoff posted-line snapshot per (league, game, player, market), settled."""
    from history.models import ProjectionSnapshot as P
    q = (db.query(P).filter(P.kind == "live", P.line_source.like("posted:%"), P.actual.isnot(None),
                            P.kickoff_at.isnot(None), P.line.isnot(None), P.sd.isnot(None)))
    best = {}
    for s in q:
        if s.dnp or s.generated_at is None or s.generated_at >= s.kickoff_at or not s.sd or s.sd <= 0:
            continue
        k = (s.league, s.game_id, s.player_id, s.market)
        if k not in best or s.generated_at > best[k].generated_at:
            best[k] = s
    return [{"league": s.league, "market": s.market, "cluster": (s.league, s.team_abbr, s.game_id),
             "week": week_of(s.kickoff_at), "proj": float(s.projected), "line": float(s.line),
             "sd": float(s.sd), "actual": float(s.actual)} for s in best.values()]


def fit_w(rows) -> float:
    num = sum((r["proj"] - r["line"]) * (r["actual"] - r["line"]) for r in rows)
    den = sum((r["proj"] - r["line"]) ** 2 for r in rows)
    return min(1.0, max(0.0, num / den)) if den > 0 else 1.0


def fit(train, variant):
    """V1 -> {None: w}; V2 -> {bucket: w} (a bucket with no training rows falls back to V1's w)."""
    w1 = fit_w(train)
    if variant == "V1":
        return {None: w1}
    out = {}
    for b in range(len(BUCKETS)):
        rows = [r for r in train if bucket(r["proj"], r["line"]) == b]
        out[b] = fit_w(rows) if rows else w1
    return out


def predict(r, ws):
    w = ws[None] if None in ws else ws[bucket(r["proj"], r["line"])]
    return r["line"] + w * (r["proj"] - r["line"])


def scales(train):
    by = defaultdict(list)
    for r in train:
        by[r["market"]].append(abs(r["actual"] - r["line"]))
    every = [x for v in by.values() for x in v]
    league = (sum(every) / len(every)) if every else 1.0
    return {m: (sum(v) / len(v) if len(v) >= MIN_MARKET_ROWS and sum(v) > 0 else league) for m, v in by.items()}, league


def walk_forward(rows, variant):
    """-> scored rows with 'pred', 'gain' and the fold's w, for one league."""
    weeks = sorted({r["week"] for r in rows})
    out = []
    for i, wk in enumerate(weeks):
        if i < FIRST_SCORED_WEEK - 1:
            continue
        train = [r for r in rows if r["week"] < wk]
        test = [r for r in rows if r["week"] == wk]
        if not train or not test:
            continue
        ws = fit(train, variant)
        sc, league_scale = scales(train)
        for r in test:
            p = predict(r, ws)
            s = sc.get(r["market"], league_scale) or 1.0
            out.append({**r, "pred": p, "gain": (abs(r["actual"] - r["proj"]) - abs(r["actual"] - p)) / s, "ws": ws})
    return out


def cal_error(rows, key):
    from core.projection_math import over_probability
    bins = defaultdict(lambda: [0, 0])
    for r in rows:
        p = over_probability(r[key], r["sd"], r["line"], skewed=True)
        b = min(9, max(0, int(p * 10)))
        bins[b][0] += 1
        bins[b][1] += r["actual"] > r["line"]
    n = sum(v[0] for v in bins.values())
    return sum(abs(v[1] / v[0] * 100 - (b * 10 + 5)) * v[0] for b, v in bins.items() if v[0]) / max(1, n)


def evaluate(scored, seed=0, boot=BOOT):
    if not scored:
        return {"n": 0}
    by = defaultdict(list)
    for r in scored:
        by[r["cluster"]].append(r["gain"])
    clusters = list(by.values())
    rng = random.Random(seed)
    draws = []
    for _ in range(boot):
        tot = cnt = 0.0
        for _ in clusters:
            c = clusters[rng.randrange(len(clusters))]
            tot += sum(c)
            cnt += len(c)
        draws.append(tot / cnt)
    draws.sort()
    mean = sum(draws) / len(draws)
    se = (sum((x - mean) ** 2 for x in draws) / (len(draws) - 1)) ** 0.5
    return {"n": len(scored), "clusters": len(clusters), "gain": sum(r["gain"] for r in scored) / len(scored),
            "lo95": draws[int(0.025 * (len(draws) - 1))], "hi95": draws[int(0.975 * (len(draws) - 1))],
            "mde": 2.8 * se, "cal_off": cal_error(scored, "proj"), "cal_on": cal_error(scored, "pred"),
            "mae_off": sum(abs(r["actual"] - r["proj"]) for r in scored) / len(scored),
            "mae_on": sum(abs(r["actual"] - r["pred"]) for r in scored) / len(scored)}


def passes(res) -> bool:
    return bool(res.get("n")) and res["lo95"] > 0 and res["cal_on"] - res["cal_off"] <= CAL_TOLERANCE


def decide(v1, v2) -> str:
    if passes(v1):
        return "V1 passes - ships (one w for the league)"
    if passes(v2):
        return "V2 passes - ships (w by gap bucket)"
    under = [v for v in (v1, v2) if v.get("mde") is not None and v["mde"] > MDE_LIMIT]
    return "neither passes" + (" (underpowered, not 'no effect')" if len(under) == 2 else "") + " - nothing changes"


def run(rows):
    """-> {league: {"V1": res, "V2": res, "decision", "final_w": {...}, "by_bucket": {...}}}."""
    out = {}
    for league in sorted({r["league"] for r in rows}):
        lr = [r for r in rows if r["league"] == league]
        s1, s2 = walk_forward(lr, "V1"), walk_forward(lr, "V2")
        v1, v2 = evaluate(s1), evaluate(s2)
        by_bucket = {BUCKET_LABELS[b]: evaluate([r for r in s1 if bucket(r["proj"], r["line"]) == b], boot=500)
                     for b in range(len(BUCKETS))}
        out[league] = {"rows": len(lr), "weeks": len({r["week"] for r in lr}), "V1": v1, "V2": v2,
                       "decision": decide(v1, v2), "final_w": {"V1": fit(lr, "V1")[None],
                                                               "V2": {BUCKET_LABELS[b]: w for b, w in fit(lr, "V2").items()}},
                       "by_bucket": by_bucket}
    return out


def report(res) -> str:
    f = lambda v, d=3: "-" if v is None else f"{v:+.{d}f}"  # noqa: E731
    L = ["## Pull toward the line (docs/ABSENCE-ANALYSIS-PLAN.md)", "",
         "| league | variant | rows | team-games | improvement (scaled) | 95% CI | MDE | calErr off -> pulled | |",
         "|---|---|---|---|---|---|---|---|---|"]
    for lg, r in res.items():
        for v in ("V1", "V2"):
            x = r[v]
            if not x.get("n"):
                L.append(f"| {lg} | {v} | 0 | | | | | | |")
                continue
            L.append(f"| {lg} | {v} | {x['n']:,} | {x['clusters']:,} | {f(x['gain'])} | [{f(x['lo95'])}, {f(x['hi95'])}] | "
                     f"{x['mde']:.3f} | {x['cal_off']:.2f} -> {x['cal_on']:.2f} | {'pass' if passes(x) else ''} |")
    L += ["", "| league | decision | w (V1, all rows) | w by gap bucket (V2) |", "|---|---|---|---|"]
    for lg, r in res.items():
        L.append(f"| {lg} | {r['decision']} | {r['final_w']['V1']:.2f} | "
                 + ", ".join(f"{k} {w:.2f}" for k, w in r["final_w"]["V2"].items()) + " |")
    L += ["", "By gap bucket (V1, secondary):", "", "| league | bucket | rows | improvement | 95% CI |", "|---|---|---|---|---|"]
    for lg, r in res.items():
        for b, x in r["by_bucket"].items():
            if x.get("n"):
                L.append(f"| {lg} | {b} | {x['n']:,} | {f(x['gain'])} | [{f(x['lo95'])}, {f(x['hi95'])}] |")
    return "\n".join(L) + "\n"


def main():
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        rows = load(db)
    finally:
        db.close()
    text = report(run(rows))
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
