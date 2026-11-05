#!/usr/bin/env python3
"""
NBA phase C (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered 5 Nov 2026): when a
rotation player is newly out, do the teammates who take his minutes produce at
their usual per-minute rate?

    python analysis/nba_rate_study.py

Fixed before running (the plan):
  team-games  absence: a rotation player (3+ of the last 10, 12+ min) who
              played 2 of the last 3 has no minutes; control: no rotation
              player missing; longer absences only: left out
  players     everyone who plays with a baseline (5+ of the team's last 10,
              10+ min); expected = baseline rate x minutes tonight
  bins        minutes change below -4, -4..+4, +4..+8, above +8; absorbers >= +4
  estimates   R = log(sum actual / sum expected) for absorbers in absence
              games; D = absence minus control at the same bin, weighted by
              absence player-games; both again over all bins
  stats       PTS (primary), REB, AST (secondary), FGA (mechanism)
  bootstrap   2,000 resamples of team-games, absence and control separately;
              MDE = 2.8 x SE; MDE > 0.05 = underpowered
Diagnostic only: nothing ships from it.
"""
import argparse
import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

WINDOW, MIN_TEAM_GAMES = 10, 5
ROTATION_GAMES, ROTATION_MIN = 3, 12.0          # who counts as an absence (as basketball/absence.py)
FRESH_GAMES, FRESH_MIN = 3, 2
SCORED_GAMES, SCORED_MIN = 5, 10.0              # who gets scored
BINS = ((-math.inf, -4.0), (-4.0, 4.0), (4.0, 8.0), (8.0, math.inf))
BIN_LABELS = ("below -4", "-4 to +4", "+4 to +8", "above +8")
ABSORBER_BINS = (2, 3)
STATS = ("pts", "reb", "ast", "fga")
PRIMARY = "pts"
BOOT = 2000
MDE_LIMIT = 0.05


def season_of(d):
    return d.year if d.month >= 8 else d.year - 1


def bin_of(dm: float) -> int:
    for i, (lo, hi) in enumerate(BINS):
        if lo <= dm < hi:
            return i
    return len(BINS) - 1


# --- data --------------------------------------------------------------------------------

def load(db):
    """-> {team_id: [{"game", "date", "season", "players": {pid: {min, pts, reb, ast, fga}}}, ...] by date}"""
    from basketball.models import Game, PlayerGameStats as S
    games = {gid: d for gid, d, st in db.query(Game.id, Game.game_date, Game.season_type)
             .filter(Game.home_team_score.isnot(None)) if st in (2, None)}
    by = defaultdict(dict)
    for gid, pid, tid, mins, pts, reb, ast, fga in db.query(
            S.game_id, S.player_id, S.team_id, S.minutes_played, S.points, S.rebounds, S.assists,
            S.field_goals_attempted).filter(S.minutes_played > 0):
        if gid in games and tid is not None:
            by[(tid, gid)][pid] = {"min": float(mins), "pts": float(pts or 0), "reb": float(reb or 0),
                                   "ast": float(ast or 0), "fga": float(fga or 0)}
    out = defaultdict(list)
    for (tid, gid), players in by.items():
        d = games[gid]
        out[tid].append({"game": gid, "date": d, "season": season_of(d), "players": players})
    for v in out.values():
        v.sort(key=lambda g: (g["date"], g["game"]))
    return out


def frame(team_games):
    """-> scored player-game rows: {cluster, set, bin, dm, ids, min, base_min, y: {stat}, e: {stat}}.
    Also the population for phase D (analysis/nba_boost_study.py)."""
    rows = []
    for tid, games in team_games.items():
        for i, g in enumerate(games):
            prior = [p for p in games[max(0, i - WINDOW):i] if p["season"] == g["season"]]
            if len(prior) < MIN_TEAM_GAMES:
                continue
            last3 = prior[-FRESH_GAMES:]
            tot = defaultdict(lambda: defaultdict(float))
            n = defaultdict(int)
            for p in prior:
                for pid, a in p["players"].items():
                    n[pid] += 1
                    for k, v in a.items():
                        tot[pid][k] += v
            rotation = [pid for pid in n if n[pid] >= ROTATION_GAMES and tot[pid]["min"] / n[pid] >= ROTATION_MIN]
            missing = [pid for pid in rotation if pid not in g["players"]]
            new = [pid for pid in missing if sum(pid in p["players"] for p in last3) >= FRESH_MIN]
            if new:
                which = "absence"
            elif not missing:
                which = "control"
            else:
                continue                      # only longer absences: already in the baseline
            for pid, a in g["players"].items():
                if n.get(pid, 0) < SCORED_GAMES or tot[pid]["min"] <= 0:
                    continue
                base_min = tot[pid]["min"] / n[pid]
                if base_min < SCORED_MIN:
                    continue
                dm = a["min"] - base_min
                rows.append({"cluster": (tid, g["game"]), "set": which, "bin": bin_of(dm), "dm": dm,
                             "player": pid, "team": tid, "game": g["game"], "date": g["date"], "season": g["season"],
                             "min": a["min"], "base_min": base_min,
                             "y": {s: a[s] for s in STATS},
                             "e": {s: tot[pid][s] / tot[pid]["min"] * a["min"] for s in STATS}})
    return rows


# --- estimates ---------------------------------------------------------------------------

def _arrays(rows, which):
    """Per-cluster sums: (n_clusters, n_bins, 1 + 2 x stats) = count, then y and e per stat."""
    import numpy as np
    idx = {}
    for r in rows:
        if r["set"] == which:
            idx.setdefault(r["cluster"], len(idx))
    arr = np.zeros((len(idx), len(BINS), 1 + 2 * len(STATS)))
    for r in rows:
        if r["set"] != which:
            continue
        c, b = idx[r["cluster"]], r["bin"]
        arr[c, b, 0] += 1
        for j, s in enumerate(STATS):
            arr[c, b, 1 + 2 * j] += r["y"][s]
            arr[c, b, 2 + 2 * j] += r["e"][s]
    return arr


def _estimates(abs_tot, ctl_tot, j):
    """From summed (bins, cols) arrays -> {R_absorb, D_absorb, R_all, D_all} for stat j."""
    y, e = 1 + 2 * j, 2 + 2 * j

    def logr(t, bins):
        sy, se = sum(t[b, y] for b in bins), sum(t[b, e] for b in bins)
        return math.log(sy / se) if sy > 0 and se > 0 else None

    def d(bins):
        w = [abs_tot[b, 0] for b in bins]
        if not sum(w):
            return None
        acc = 0.0
        for b, wb in zip(bins, w):
            if not wb:
                continue
            la, lc = logr(abs_tot, [b]), logr(ctl_tot, [b])
            if la is None or lc is None:
                return None
            acc += wb / sum(w) * (la - lc)
        return acc

    every = tuple(range(len(BINS)))
    return {"R_absorb": logr(abs_tot, ABSORBER_BINS), "D_absorb": d(ABSORBER_BINS),
            "R_all": logr(abs_tot, every), "D_all": d(every)}


def evaluate(rows, seed=0, boot=BOOT):
    import numpy as np
    A, C = _arrays(rows, "absence"), _arrays(rows, "control")
    out = {"clusters": {"absence": len(A), "control": len(C)},
           "rows": {"absence": int(A[:, :, 0].sum()) if len(A) else 0, "control": int(C[:, :, 0].sum()) if len(C) else 0},
           "per_bin": {}, "mean_dm": {}}
    for which in ("absence", "control"):
        sub = [r["dm"] for r in rows if r["set"] == which]
        out["mean_dm"][which] = sum(sub) / len(sub) if sub else None
    if not len(A) or not len(C):
        out["stats"] = {}
        return out
    a_tot, c_tot = A.sum(axis=0), C.sum(axis=0)
    rng = np.random.default_rng(seed)
    flatA, flatC = A.reshape(len(A), -1), C.reshape(len(C), -1)
    draws = defaultdict(lambda: defaultdict(list))
    for _ in range(boot):
        wa = np.bincount(rng.integers(0, len(A), len(A)), minlength=len(A))
        wc = np.bincount(rng.integers(0, len(C), len(C)), minlength=len(C))
        ba, bc = (wa @ flatA).reshape(a_tot.shape), (wc @ flatC).reshape(c_tot.shape)
        for j, s in enumerate(STATS):
            for k, v in _estimates(ba, bc, j).items():
                if v is not None:
                    draws[s][k].append(v)
    out["stats"] = {}
    for j, s in enumerate(STATS):
        point = _estimates(a_tot, c_tot, j)
        res = {}
        for k, v in point.items():
            ds = sorted(draws[s][k])
            if v is None or len(ds) < 100:
                res[k] = {"est": v}
                continue
            mean = sum(ds) / len(ds)
            se = (sum((x - mean) ** 2 for x in ds) / (len(ds) - 1)) ** 0.5
            res[k] = {"est": v, "lo": ds[int(0.025 * (len(ds) - 1))], "hi": ds[int(0.975 * (len(ds) - 1))],
                      "mde": 2.8 * se}
        out["stats"][s] = res
        y, e = 1 + 2 * j, 2 + 2 * j
        out["per_bin"][s] = {lab: {"absence": (a_tot[b, y] / a_tot[b, e]) if a_tot[b, e] else None,
                                   "control": (c_tot[b, y] / c_tot[b, e]) if c_tot[b, e] else None,
                                   "n_absence": int(a_tot[b, 0]), "n_control": int(c_tot[b, 0])}
                             for b, lab in enumerate(BIN_LABELS)}
    return out


def _powered(x):
    return x.get("mde") is not None and x["mde"] <= MDE_LIMIT


def decide(res) -> str:
    """The pre-registered reading of the PTS result."""
    pts = (res.get("stats") or {}).get(PRIMARY) or {}
    R, D = pts.get("R_absorb") or {}, pts.get("D_absorb") or {}
    if "hi" not in R:
        return "no result (not enough data)"
    if not _powered(R):
        return "underpowered (R) - recorded as such, not as no effect"
    if R["hi"] < 0:
        if "hi" in D and D["hi"] < 0:
            return ("rate falls, absence-specific -> next: minutes x fitted rate with an absence rate term by "
                    "minutes-change bin, projection harness clustered by team-game, rule as A on PTS")
        if "hi" in D and not _powered(D):
            return "rate falls; whether it's absence-specific is underpowered (D) -> next step not chosen yet"
        return ("rate falls with extra minutes in general -> next: minutes x a general rate-vs-minutes curve "
                "(all games, no absence term), same test")
    if R["lo"] > 0:
        return "rate RISES for absorbers -> the rate isn't why projections ran high; NBA absence work stops for a new plan"
    return "rate isn't the cause (interval includes 0, powered) -> NBA absence work stops until a new plan"


def report(res) -> str:
    pct = lambda v: "-" if v is None else f"{(math.exp(v) - 1) * 100:+.1f}%"  # noqa: E731
    f = lambda v, d=3: "-" if v is None else f"{v:+.{d}f}"  # noqa: E731
    L = ["## NBA phase C - per-minute rates when a rotation player is newly out (docs/ABSENCE-ANALYSIS-PLAN.md)",
         f"Team-games: {res['clusters']['absence']:,} with a new absence, {res['clusters']['control']:,} control. "
         f"Player-games scored: {res['rows']['absence']:,} / {res['rows']['control']:,}.",
         "Mean minutes change: " + ", ".join(f"{k} {f(v, 2)}" for k, v in res["mean_dm"].items()), "",
         "| stat | estimate | log ratio | as % | 95% CI | smallest detectable | |",
         "|---|---|---|---|---|---|---|"]
    names = {"R_absorb": "R absorbers (absence games)", "D_absorb": "D absorbers (absence - control, same bin)",
             "R_all": "R everyone (absence games)", "D_all": "D everyone"}
    for s, by in (res.get("stats") or {}).items():
        for k, label in names.items():
            x = by.get(k) or {}
            ci = f"[{f(x['lo'])}, {f(x['hi'])}]" if "lo" in x else "-"
            flag = "" if "mde" not in x else ("" if _powered(x) else "underpowered")
            L.append(f"| {s.upper()}{' (primary)' if s == PRIMARY else ''} | {label} | {f(x.get('est'))} | "
                     f"{pct(x.get('est'))} | {ci} | {f(x.get('mde'))} | {flag} |")
    L += ["", "Actual / expected per minutes-change bin (1.00 = his usual rate):", "",
          "| stat | bin | absence | control | rows absence | rows control |", "|---|---|---|---|---|---|"]
    for s, bins in res.get("per_bin", {}).items():
        for lab, v in bins.items():
            g = lambda x: "-" if x is None else f"{x:.3f}"  # noqa: E731
            L.append(f"| {s.upper()} | {lab} | {g(v['absence'])} | {g(v['control'])} | {v['n_absence']:,} | {v['n_control']:,} |")
    L += ["", f"**Reading (fixed before the run): {decide(res)}**"]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        rows = frame(load(db))
    finally:
        db.close()
    text = report(evaluate(rows, seed=args.seed))
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
