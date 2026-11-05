#!/usr/bin/env python3
"""
NBA phase D (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered 5 Nov 2026): of the
points the teammates-out boost adds, how many actually show up?

    python analysis/nba_boost_study.py --probe              # seconds per player-game -> runtime rule
    python analysis/nba_boost_study.py --compute [--half]   # resumable; run again until it says done
    python analysis/nba_boost_study.py --report [--half]

Fixed before running (the plan):
  population   regular season 2023-24 on; team-games and scored players exactly
               as phase C (analysis/nba_rate_study.frame): new absence vs full roster
  engine       live settings (off), as of the game date; absences from box scores
  boost f      the raw factor at x1.0 (basketball/absence.boost, new absences
               only), coefficients fitted walk-forward: season S uses seasons < S
  measures     1  beta:     Y - P0 = a + beta x (P1 - P0)               (PTS primary)
               2  beta_min: Ma - Mproj = a + beta_min x Mproj x (f - 1)
               3  mean Y - P0 and Ma - Mproj, absence vs full roster, and the difference
               4  mean Mproj / base in absence games (descriptive)
  bootstrap    2,000 resamples of team-games (absence and control separately)
  power        MDE <= 0.3 for beta and beta_min; <= 0.15 PTS and 0.5 minutes for measure 3
  runtime      over 30 minutes for the full run -> a random half of team-games (seed 0)
Diagnostic only: nothing ships from it. A "calibrated" result goes to the D2 shadow test.
"""
import argparse
import json
import os
import random
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FIRST_SEASON = 2023
STATS = (("pts", "points"), ("reb", "rebounds"), ("ast", "assists"))
PRIMARY = "pts"
BOOT = 2000
BETA_MDE, BIAS_MDE_PTS, BIAS_MDE_MIN = 0.3, 0.15, 0.5
RUNTIME_LIMIT_S = 30 * 60
CACHE = "/tmp/nba_boost_cache.jsonl"
COEFFS_CACHE = "/tmp/nba_boost_coeffs.json"


# --- population -------------------------------------------------------------------------

def population(db):
    """Phase C's scored player-games from FIRST_SEASON on, in a fixed random order of team-games."""
    from analysis import nba_rate_study as rs
    rows = [r for r in rs.frame(rs.load(db)) if r["season"] >= FIRST_SEASON]
    clusters = sorted({r["cluster"] for r in rows})
    random.Random(0).shuffle(clusters)
    rank = {c: i for i, c in enumerate(clusters)}
    rows.sort(key=lambda r: (rank[r["cluster"]], r["player"]))
    return rows, clusters


def half_of(clusters):
    """The runtime rule's random half: the first half of the seeded order."""
    return set(clusters[: len(clusters) // 2])


def key(r):
    return f"{r['game']}:{r['player']}"


# --- coefficients, walk-forward -------------------------------------------------------------

def season_coeffs(db, seasons, path=COEFFS_CACHE):
    """{season: {alpha_same, alpha_other}} fitted on fresh-only rows of earlier seasons only.
    The same point estimates absence_fit.fit returns (OLS, shrunk, floored at 0), without its bootstrap."""
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        if all(str(s) in got for s in seasons):
            return {int(k): v for k, v in got.items()}
    from analysis import absence_fit
    from core import absence
    rows = absence_fit.nba_rows(db, fresh_only=True)
    out = {}
    for S in seasons:
        train = [r for r in rows if r["season"] < S]
        if not train:
            continue
        _, a_s, a_o = absence_fit.ols(train)
        n_abs = sum(1 for r in train if r["x_same"] or r["x_other"])
        out[S] = {"alpha_same": max(0.0, absence.shrink(a_s, n_abs)), "alpha_other": max(0.0, absence.shrink(a_o, n_abs)),
                  "n_absence_rows": n_abs, "train_seasons": sorted({r["season"] for r in train})}
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({str(k): v for k, v in out.items()}, fh)
    return out


def _coeffs(c):
    from analysis.absence_fit import SPORTS
    from core import absence
    cfg = SPORTS["nba"]
    return absence.Coeffs(alpha_same=c["alpha_same"], alpha_other=c["alpha_other"], cap=cfg["cap"],
                          ceiling=cfg["ceiling"])


# --- one player-game ---------------------------------------------------------------------

def one(db, r, coeffs, games, project=None):
    """Off projections, the boost's f and base, and actuals for one scored player-game."""
    from basketball import absence as nba_absence
    from basketball.projection_engine import DEFAULT_CONFIG, project_player_stat
    project = project or project_player_stat
    c = coeffs.get(r["season"])
    if c is None:
        return None
    home, away = games[r["game"]]
    is_home = r["team"] == home
    opp = away if is_home else home
    f, _, _ = nba_absence.boost(db, r["player"], r["team"], r["date"], as_of=r["date"], coeffs=_coeffs(c),
                                fresh_only=True)
    base = (nba_absence.window(db, r["team"], r["date"]).get(r["player"]) or (0, None))[1]
    p0, mproj = {}, None
    for s, col in STATS:
        res = project(db, r["player"], opp, col, is_home, as_of=r["date"], config=DEFAULT_CONFIG)
        if res is None:
            return None
        p0[s] = float(res["projected"])
        mproj = float(res["projected_minutes"])
    return {"key": key(r), "cluster": list(r["cluster"]), "set": r["set"], "season": r["season"], "f": float(f),
            "base": base, "mproj": mproj, "ma": r["min"], "p0": p0, "y": {s: r["y"][s] for s, _ in STATS}}


def _lines(path):
    """Parsed cache lines. A line cut off by a killed run is ignored (that row is simply redone)."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def done_keys(path):
    return {r["key"] for r in _lines(path)}


def compute(db, rows, coeffs, cache=CACHE, budget_s=540.0, max_rows=None, log=print, project=None):
    """Work through `rows` not yet in the cache. -> (done this call, seconds, remaining)."""
    from basketball.models import Game
    from core.request_cache import clear
    games = {gid: (h, a) for gid, h, a in db.query(Game.id, Game.home_team_id, Game.away_team_id)}
    have = done_keys(cache)
    todo = [r for r in rows if key(r) not in have]
    start, n = time.time(), 0
    with open(cache, "a", encoding="utf-8") as fh:
        fh.write("\n")                      # closes a line a killed run may have cut off
        for r in todo:
            if time.time() - start > budget_s or (max_rows is not None and n >= max_rows):
                break
            out = one(db, r, coeffs, games, project=project)
            fh.write(json.dumps(out if out else {"key": key(r), "skipped": True}) + "\n")
            n += 1
            fh.flush()
            if n % 300 == 0:
                clear(db)
    return n, time.time() - start, len(todo) - n


# --- estimates -------------------------------------------------------------------------

def load_cache(path, keep=None):
    out, seen = [], set()
    for r in _lines(path):
        if r["key"] in seen:
            continue
        seen.add(r["key"])
        if r.get("skipped") or (keep is not None and tuple(r["cluster"]) not in keep):
            continue
        out.append(r)
    return out


def _cluster_matrix(rows, cols):
    """Per-cluster sums of the given per-row columns. -> (n_clusters, len(cols)) array."""
    import numpy as np
    idx = {}
    for r in rows:
        idx.setdefault(tuple(r["cluster"]), len(idx))
    m = np.zeros((len(idx), len(cols)))
    for r in rows:
        c = idx[tuple(r["cluster"])]
        for j, fn in enumerate(cols):
            m[c, j] += fn(r)
    return m


def _slope(t):
    """From summed [n, sx, sd, sxx, sxd] -> OLS slope of d on x."""
    n, sx, sd, sxx, sxd = t
    den = n * sxx - sx * sx
    return (n * sxd - sx * sd) / den if den > 0 else None


def _boot(mats, stat_fn, seed, boot):
    """Point estimate, 95% CI and MDE for stat_fn(*summed arrays), resampling each matrix's clusters."""
    import numpy as np
    point = stat_fn(*[m.sum(axis=0) for m in mats])
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(boot):
        sums = [np.bincount(rng.integers(0, len(m), len(m)), minlength=len(m)) @ m for m in mats]
        v = stat_fn(*sums)
        if v is not None:
            draws.append(v)
    if point is None or len(draws) < 100:
        return {"est": point}
    draws.sort()
    mean = sum(draws) / len(draws)
    se = (sum((x - mean) ** 2 for x in draws) / (len(draws) - 1)) ** 0.5
    return {"est": float(point), "lo": float(draws[int(0.025 * (len(draws) - 1))]),
            "hi": float(draws[int(0.975 * (len(draws) - 1))]), "mde": float(2.8 * se), "n_clusters": len(mats[0])}


def passthrough(rows, x_fn, d_fn, seed=0, boot=BOOT):
    m = _cluster_matrix(rows, [lambda r: 1.0, x_fn, d_fn, lambda r: x_fn(r) ** 2, lambda r: x_fn(r) * d_fn(r)])
    return _boot([m], _slope, seed, boot) if len(m) else {"est": None}


def mean_and_diff(absence_rows, control_rows, d_fn, seed=0, boot=BOOT):
    A = _cluster_matrix(absence_rows, [lambda r: 1.0, d_fn])
    C = _cluster_matrix(control_rows, [lambda r: 1.0, d_fn])
    mean = lambda t: t[1] / t[0] if t[0] else None  # noqa: E731
    out = {"absence": _boot([A], mean, seed, boot) if len(A) else {"est": None},
           "control": _boot([C], mean, seed + 1, boot) if len(C) else {"est": None}}
    if len(A) and len(C):
        out["diff"] = _boot([A, C], lambda a, c: (a[1] / a[0] - c[1] / c[0]) if a[0] and c[0] else None, seed + 2, boot)
    return out


def evaluate(rows, seed=0, boot=BOOT):
    A = [r for r in rows if r["set"] == "absence"]
    C = [r for r in rows if r["set"] == "control"]
    res = {"rows": {"absence": len(A), "control": len(C)},
           "clusters": {"absence": len({tuple(r["cluster"]) for r in A}), "control": len({tuple(r["cluster"]) for r in C})},
           "boosted_share": (sum(1 for r in A if r["f"] > 1.0 + 1e-9) / len(A)) if A else None,
           "mean_f": (sum(r["f"] for r in A) / len(A)) if A else None, "beta": {}, "bias": {}}
    for s, _ in STATS:
        res["beta"][s] = passthrough(A, lambda r, s=s: r["p0"][s] * (r["f"] - 1), lambda r, s=s: r["y"][s] - r["p0"][s],
                                     seed, boot)
        res["bias"][s] = mean_and_diff(A, C, lambda r, s=s: r["y"][s] - r["p0"][s], seed, boot)
    res["beta_min"] = passthrough(A, lambda r: r["mproj"] * (r["f"] - 1), lambda r: r["ma"] - r["mproj"], seed, boot)
    res["bias"]["min"] = mean_and_diff(A, C, lambda r: r["ma"] - r["mproj"], seed, boot)
    ref = [r["mproj"] / r["base"] for r in A if r["base"]]
    ref_b = [r["mproj"] / r["base"] for r in A if r["base"] and r["f"] > 1.0 + 1e-9]
    res["reference"] = {"all": (sum(ref) / len(ref)) if ref else None, "n": len(ref),
                        "boosted": (sum(ref_b) / len(ref_b)) if ref_b else None, "n_boosted": len(ref_b)}
    return res


def _powered(x, limit):
    return x.get("mde") is not None and x["mde"] <= limit


def decide(res) -> str:
    """The pre-registered reading of the PTS result."""
    b = res["beta"].get(PRIMARY) or {}
    if "lo" not in b:
        return "no result (not enough data)"
    if not _powered(b, BETA_MDE):
        return "underpowered (beta) - recorded as such, not as no effect"
    if b["lo"] > 0:
        return (f"calibrated: the boost carries a real signal; w_absence = {b['est']:.2f} goes to the D2 shadow "
                "test (nothing ships from D)")
    if b["hi"] < 0:
        return "the boost points the wrong way - closed"
    ctl_p = res["bias"][PRIMARY]["control"]
    ctl_m = res["bias"]["min"]["control"]
    lead = ("hi" in ctl_p and ctl_p["hi"] < 0 and "hi" in ctl_m and ctl_m["hi"] < 0)
    return ("already reflected: the off engine accounts for new absences on average - the boost is closed"
            + ("; full-roster games are over-projected (PTS and minutes) - lead for a separate 'full roster' plan"
               if lead else ""))


def report(res, sample_note="") -> str:
    f = lambda v, d=3: "-" if v is None else f"{v:+.{d}f}"  # noqa: E731

    def line(label, x, limit):
        ci = f"[{f(x['lo'])}, {f(x['hi'])}]" if "lo" in x else "-"
        flag = "" if "mde" not in x else ("" if _powered(x, limit) else "underpowered")
        return f"| {label} | {f(x.get('est'))} | {ci} | {f(x.get('mde'))} | {flag} |"

    L = ["## NBA phase D - does the boost's extra show up? (docs/ABSENCE-ANALYSIS-PLAN.md)",
         f"Player-games: {res['rows']['absence']:,} in {res['clusters']['absence']:,} new-absence team-games, "
         f"{res['rows']['control']:,} in {res['clusters']['control']:,} full-roster team-games. {sample_note}",
         f"Boost: {100 * (res['boosted_share'] or 0):.0f}% of absence player-games get f > 1; mean f "
         f"{(res['mean_f'] or 0):.3f}.", "",
         "**1-2. Pass-through (1 = the boost's extra shows up in full, 0 = none of it)**", "",
         "| measure | estimate | 95% CI | smallest detectable | |", "|---|---|---|---|---|"]
    for s, _ in STATS:
        L.append(line(f"beta {s.upper()}{' (primary)' if s == PRIMARY else ''}", res["beta"][s], BETA_MDE))
    L.append(line("beta_min (minutes)", res["beta_min"], BETA_MDE))
    L += ["", "**3. Actual minus off projection, by roster state**", "",
          "| stat | absence games | full roster | difference | smallest detectable (diff) |", "|---|---|---|---|---|"]
    for s in [x for x, _ in STATS] + ["min"]:
        b = res["bias"][s]
        ci = lambda x: f"{f(x.get('est'))} [{f(x.get('lo'))}, {f(x.get('hi'))}]" if "lo" in x else f(x.get("est"))  # noqa: E731
        d = b.get("diff", {})
        L.append(f"| {'MINUTES' if s == 'min' else s.upper()} | {ci(b['absence'])} | {ci(b['control'])} | {ci(d)} | {f(d.get('mde'))} |")
    ref = res["reference"]
    r_all = "-" if ref["all"] is None else f"{ref['all']:.3f}"
    r_b = "-" if ref["boosted"] is None else f"{ref['boosted']:.3f}"
    L += ["", f"**4. Reference check:** engine minutes / boost base = {r_all} over {ref['n']:,} absence "
              f"player-games; {r_b} where f > 1 ({ref['n_boosted']:,}).",
          "", f"**Reading (fixed before the run): {decide(res)}**"]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--probe", action="store_true", help="time 300 player-games and apply the runtime rule")
    ap.add_argument("--compute", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--half", action="store_true", help="the runtime rule's random half of team-games")
    ap.add_argument("--budget", type=float, default=150.0, help="seconds per --compute call")
    ap.add_argument("--cache", default=CACHE)
    args = ap.parse_args(argv)
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        rows, clusters = population(db)
        keep = half_of(clusters) if args.half else None
        if keep is not None:
            rows = [r for r in rows if r["cluster"] in keep]
        if args.probe or args.compute:
            coeffs = season_coeffs(db, sorted({r["season"] for r in rows}))
            n, secs, left = compute(db, rows, coeffs, args.cache, budget_s=args.budget,
                                    max_rows=300 if args.probe else None)
            if args.probe:
                per = secs / max(1, n)
                total = per * len(rows)
                print(f"{per:.3f} s per player-game; full run of {len(rows):,} = {total / 60:.0f} minutes -> "
                      + ("over 30 minutes: use --half (runtime rule)" if total > RUNTIME_LIMIT_S and not args.half
                         else "within the limit"))
            else:
                print(f"{n:,} done this call in {secs / 60:.1f} min; {left:,} left" + ("" if left else " - DONE"))
        if args.report:
            got = load_cache(args.cache, keep)
            want = len(rows)
            have = len(done_keys(args.cache) & {key(r) for r in rows})
            if have < want:
                print(f"Not finished: {have:,} of {want:,}. Run --compute again.")
                return 1
            note = "Random half of team-games (runtime rule, seed 0)." if args.half else "Every team-game."
            text = report(evaluate(got), note)
            print(text)
            summary = os.getenv("GITHUB_STEP_SUMMARY")
            if summary:
                with open(summary, "a", encoding="utf-8") as fh:
                    fh.write(text + "\n")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
