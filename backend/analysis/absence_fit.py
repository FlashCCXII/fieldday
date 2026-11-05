#!/usr/bin/env python3
"""
Fit and check the teammates-out model (item 27b / 27f).

    python analysis/absence_fit.py --sport nba --sport nfl            # report only
    python analysis/absence_fit.py --sport nba --write                # also save the coefficients

WHAT IT MEASURES
For every team game, who in the rotation DIDN'T play (box scores - "who
actually played", which is all the history has; pre-game statuses only start
with the injury archive in Nov 2026), and how the remaining players'
opportunity moved against their own recent baseline:

    NBA   minutes          window: the team's last 10 games
    NFL   targets          window: the team's last 6 games (same season)

It fits, on every season but the last, how much of the vacated opportunity
reaches each remaining player (core/absence.py: alpha_same for the same
position, alpha_other spread over everyone), shrinks the fit toward "no
change", then scores it on the LAST season it never saw - on the absence
slice only, because averaged over all games the effect washes out (27f).

READING THE RESULT
    dMAE < 0 with P(better) >= 0.95 on the held-out season   -> worth a
    projection-level backtest: analysis/backtest.py --league nba|nfl
    --redistribution-sweep --only-teammate-out (NFL rows "learned x...")
    anything else                                             -> leave it off
This is a BEST-CASE test: it knows who was out from the box score, which a
live pick only knows from the injury report. Don't quote it as live accuracy.
"""
import argparse
import json
import math
import os
import random
import sys
from collections import defaultdict
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import absence  # noqa: E402

BOOTSTRAP = 2000
# Smallest improvement in the opportunity unit worth having; a test whose
# minimum detectable effect is bigger than this was too weak to judge.
UNDERPOWERED = {"nba": 0.5, "nfl": 0.5}
SPORTS = {
    # window, min games in window to count as rotation, rotation threshold, unit
    "nba": {"window": 10, "min_games": 3, "rotation": 12.0, "unit": "minutes", "min_base": 4.0, "ceiling": 40.0, "cap": 1.5},
    "nfl": {"window": 6, "min_games": 2, "rotation": 0.05, "unit": "targets", "min_base": 0.5, "ceiling": None, "cap": 1.5},
}


# --- rows ------------------------------------------------------------------------

FRESH_GAMES, FRESH_MIN = 3, 2      # "new" absence: he played 2 of the team's last 3


def build_rows(team_games, positions, cfg, rotation_by_share=False, fresh_only=False):
    """
    team_games: {team: [(season, game_key, {player: amount})] in date order}
    -> rows [{season, team, game, player, base, y, x_same, x_other, absent}] for
    every player who played, measured against his own baseline in the window.

    fresh_only: only NEW absences count - a teammate who also missed most of
    the last few games is already in everyone's recent form, so he's left out
    of the picture (not counted as vacating anything). This is the version
    that can't double-count what the engine's recency weighting already sees.
    """
    rows = []
    w, need = cfg["window"], cfg["min_games"]
    for team, games in team_games.items():
        for i, (season, gkey, played) in enumerate(games):
            prior = [g for g in games[max(0, i - w):i] if g[0] == season]
            if len(prior) < max(need, 3):
                continue
            acc = defaultdict(list)
            for _, _, p in prior:
                for pid, amt in p.items():
                    acc[pid].append(amt)
            team_total = sum(sum(p.values()) for _, _, p in prior) / len(prior)
            base = {pid: sum(v) / len(v) for pid, v in acc.items()}
            def rotation(pid):  # noqa: E306
                if len(acc[pid]) < need:
                    return False
                return (base[pid] / team_total >= cfg["rotation"]) if rotation_by_share and team_total else base[pid] >= cfg["rotation"]
            recent3 = [p for _, _, p in prior[-FRESH_GAMES:]]
            def fresh(pid):  # noqa: E306
                return sum(pid in p for p in recent3) >= FRESH_MIN
            mates = []
            for pid in base:
                out = pid not in played and rotation(pid)
                if out and fresh_only and not fresh(pid):
                    continue                        # long-term absence: already in recent form
                mates.append(absence.Mate(ref=str(pid), base=base[pid], pos=positions.get(pid),
                                          p_out=1.0 if out else 0.0))
            n_absent = sum(1 for m in mates if m.p_out)
            for pid, amt in played.items():
                if pid not in base or base[pid] < cfg["min_base"]:
                    continue
                me = next((m for m in mates if m.ref == str(pid)), None)
                if me is None:
                    continue
                xs, xo, _ = absence.features(me, mates)
                rows.append({"season": season, "team": team, "game": gkey, "player": pid, "base": base[pid],
                             "y": amt - base[pid], "actual": amt, "x_same": xs, "x_other": xo, "absent": n_absent})
    return rows


def nba_rows(db, fresh_only=False):
    from basketball.models import Game, Player, PlayerGameStats as S
    games = {gid: (d, h, a) for gid, d, h, a, st in db.query(Game.id, Game.game_date, Game.home_team_id,
                                                               Game.away_team_id, Game.season_type)
             .filter(Game.home_team_score.isnot(None)) if st != 1}
    played = defaultdict(dict)
    for gid, pid, tid, mins in db.query(S.game_id, S.player_id, S.team_id, S.minutes_played).filter(S.minutes_played > 0):
        if gid in games and tid is not None:
            played[(gid, tid)][pid] = float(mins)
    team_games = defaultdict(list)
    for (gid, tid), p in played.items():
        d = games[gid][0]
        season = d.year if d.month >= 8 else d.year - 1
        team_games[tid].append((season, (d, gid), p))
    for v in team_games.values():
        v.sort(key=lambda g: g[1])
    positions = dict(db.query(Player.id, Player.position))
    return build_rows(team_games, positions, SPORTS["nba"], fresh_only=fresh_only)


def nfl_rows(db, fresh_only=False):
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats as S
    games = {gid: (season, week) for gid, season, week in db.query(NFLGame.id, NFLGame.season, NFLGame.week)
             .filter(NFLGame.home_score.isnot(None))}
    pos = {pid: p for pid, p in db.query(NFLPlayer.id, NFLPlayer.position).filter(NFLPlayer.position.in_(("WR", "TE", "RB", "FB")))}
    played = defaultdict(dict)
    for gid, pid, team, tgt, snaps, rush in db.query(S.game_id, S.player_id, S.team_abbr, S.targets,
                                                     S.offense_snaps, S.rushing_attempts):
        if gid not in games or pid not in pos or not team:
            continue
        if (snaps or 0) > 0 or (tgt or 0) > 0 or (rush or 0) > 0:
            played[(gid, team)][pid] = float(tgt or 0)
    team_games = defaultdict(list)
    for (gid, team), p in played.items():
        season, week = games[gid]
        team_games[team].append((season, (season, week or 0, gid), p))
    for v in team_games.values():
        v.sort(key=lambda g: g[1])
    return build_rows(team_games, pos, SPORTS["nfl"], rotation_by_share=True, fresh_only=fresh_only)


# --- fit and evaluate --------------------------------------------------------------

def ols(rows):
    """y = c + a_same x_same + a_other x_other (normal equations, 3x3)."""
    xtx = [[0.0] * 3 for _ in range(3)]
    xty = [0.0] * 3
    for r in rows:
        x = (1.0, r["x_same"], r["x_other"])
        for i in range(3):
            xty[i] += x[i] * r["y"]
            for j in range(3):
                xtx[i][j] += x[i] * x[j]
    return _solve(xtx, xty)


def _solve(a, b):
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[piv][c]) < 1e-12:
            return [0.0] * n
        m[c], m[piv] = m[piv], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def _clusters(rows):
    by = defaultdict(list)
    for r in rows:
        by[(r["team"], r["game"])].append(r)
    return list(by.values())


def fit(rows, seed=0):
    """Fitted, shrunk coefficients with bootstrap 95% intervals (resampling team-games)."""
    c, a_s, a_o = ols(rows)
    n_abs = sum(1 for r in rows if r["x_same"] or r["x_other"])
    rng = random.Random(seed)
    cl = _clusters(rows)
    boots = []
    for _ in range(BOOTSTRAP if len(cl) > 20 else 0):
        sample = [r for g in (rng.choice(cl) for _ in cl) for r in g]
        boots.append(ols(sample))
    ci = lambda k: _ci([b[k] for b in boots]) if boots else (None, None)  # noqa: E731
    out = {"intercept": c, "alpha_same_raw": a_s, "alpha_other_raw": a_o,
           "alpha_same_ci": ci(1), "alpha_other_ci": ci(2), "n_rows": len(rows), "n_absence_rows": n_abs,
           # Shrunk toward "no change", and never negative: a vacated share
           # doesn't take minutes AWAY from the players who are left.
           "alpha_same": max(0.0, absence.shrink(a_s, n_abs)), "alpha_other": max(0.0, absence.shrink(a_o, n_abs))}
    # Spread: how much wider the misses are on absence rows, per unit of boost.
    abs_rows = [r for r in rows if r["x_same"] or r["x_other"]]
    plain = [r for r in rows if not (r["x_same"] or r["x_other"])]
    if len(abs_rows) > 30 and len(plain) > 30:
        sd_abs = _sd([r["y"] - out["alpha_same"] * r["x_same"] - out["alpha_other"] * r["x_other"] for r in abs_rows])
        sd_plain = _sd([r["y"] for r in plain])
        boost = sum((out["alpha_same"] * r["x_same"] + out["alpha_other"] * r["x_other"]) / r["base"] for r in abs_rows) / len(abs_rows)
        out["gamma_sd"] = max(0.0, min(2.0, (sd_abs / sd_plain - 1) / boost)) if boost > 0.01 and sd_plain > 0 else 0.0
    else:
        out["gamma_sd"] = 0.0
    return out


def evaluate(rows, coef, cap, ceiling=None, seed=1):
    """Held-out absence slice: |actual - baseline| vs |actual - baseline x factor|, paired bootstrap."""
    c = absence.Coeffs(alpha_same=coef["alpha_same"], alpha_other=coef["alpha_other"], cap=cap, ceiling=ceiling)
    slice_ = [r for r in rows if r["x_same"] or r["x_other"]]
    if not slice_:
        return {"n": 0}
    e0, e1, b0, b1 = [], [], [], []
    for r in slice_:
        level = r["base"] + c.alpha_same * r["x_same"] + c.alpha_other * r["x_other"]
        if ceiling:
            level = min(level, max(r["base"], ceiling))
        pred = r["base"] * min(cap, max(1.0, level / r["base"]))
        e0.append(abs(r["actual"] - r["base"]))
        e1.append(abs(r["actual"] - pred))
        b0.append(r["base"] - r["actual"])
        b1.append(pred - r["actual"])
    # Resample TEAM-GAMES, not rows: players in one game aren't independent,
    # and a row bootstrap overstates certainty (the 3 Nov "P = 1.00" did).
    by = defaultdict(list)
    for r, a, b in zip(slice_, e0, e1):
        by[(r["team"], r["game"])].append(a - b)          # improvement: + = better
    clusters = list(by.values())
    rng = random.Random(seed)
    boots = []
    for _ in range(BOOTSTRAP if len(clusters) > 1 else 0):
        tot = cnt = 0.0
        for _ in clusters:
            c_ = clusters[rng.randrange(len(clusters))]
            tot += sum(c_)
            cnt += len(c_)
        boots.append(tot / cnt)
    se = _sd(boots) if len(boots) > 1 else float("nan")
    return {"n": len(slice_), "clusters": len(clusters), "mae_before": _mean(e0), "mae_after": _mean(e1),
            "dmae": _mean(e1) - _mean(e0), "bias_before": _mean(b0), "bias_after": _mean(b1),
            "gain_ci": (_ci(boots) if boots else (None, None)),
            "gain_lower": (sorted(boots)[int(0.025 * (len(boots) - 1))] if boots else None),
            "mde": 2.8 * se, "p_better": (sum(b > 0 for b in boots) / len(boots)) if boots else None}


def _mean(v):
    return sum(v) / len(v) if v else float("nan")


def _sd(v):
    m = _mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / max(1, len(v) - 1))


def _ci(v):
    v = sorted(v)
    return (v[int(0.025 * (len(v) - 1))], v[int(0.975 * (len(v) - 1))])


def run(rows, sport, test_season=None, variant="all absences"):
    seasons = sorted({r["season"] for r in rows})
    if len(seasons) < 2:
        return {"sport": sport, "error": f"need two seasons, have {seasons}"}
    test = test_season or seasons[-1]
    train = [r for r in rows if r["season"] != test and r["season"] < test]
    held = [r for r in rows if r["season"] == test]
    cfg = SPORTS[sport]
    coef = fit(train)
    ev = evaluate(held, coef, cfg["cap"], cfg["ceiling"])
    # docs/ABSENCE-ANALYSIS-PLAN.md: pass only if the cluster-bootstrap lower
    # bound of the improvement is above 0; say "underpowered" when the test
    # couldn't have seen a meaningful effect, rather than "no effect".
    if not ev.get("n"):
        verdict = "no absence events in the held-out season"
    elif ev.get("gain_lower") is not None and ev["gain_lower"] > 0:
        verdict = "improves the held-out absence slice - run the projection backtest next"
    elif ev.get("mde", 0) > UNDERPOWERED[sport]:
        verdict = (f"underpowered - the test could only detect a {ev['mde']:.2f}-{cfg['unit']} improvement; "
                   "no conclusion either way")
    else:
        verdict = "no reliable improvement on the held-out slice - leave it off"
    return {"sport": sport, "variant": variant, "unit": cfg["unit"], "train_seasons": sorted({r["season"] for r in train}),
            "test_season": test, **coef, "heldout": ev, "verdict": verdict, "cap": cfg["cap"],
            "ceiling": cfg["ceiling"], "best_case_note": "absences from box scores (who actually played)"}


def report(res) -> str:
    if "error" in res:
        return f"### {res['sport'].upper()}\n\n{res['error']}\n"
    h = res["heldout"]
    f = lambda v: "-" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.3f}"  # noqa: E731
    ci = lambda t: f"[{f(t[0])}, {f(t[1])}]" if t and t[0] is not None else "-"  # noqa: E731
    lines = [
        f"### {res['sport'].upper()} - teammates out ({res['unit']}, {res.get('variant', 'all absences')})",
        f"Train {res['train_seasons']}, held out {res['test_season']}. {res['best_case_note']}.",
        "",
        "| | raw fit | 95% CI | shrunk (used) |", "|---|---|---|---|",
        f"| alpha same position | {f(res['alpha_same_raw'])} | {ci(res['alpha_same_ci'])} | {f(res['alpha_same'])} |",
        f"| alpha everyone | {f(res['alpha_other_raw'])} | {ci(res['alpha_other_ci'])} | {f(res['alpha_other'])} |",
        f"| spread widening (gamma) | | | {f(res['gamma_sd'])} |",
        "",
        f"Rows: {res['n_rows']:,} ({res['n_absence_rows']:,} with a rotation teammate out).",
        "",
        f"Held-out absence slice, n={h.get('n', 0):,} rows in {h.get('clusters', 0):,} team-games: "
        f"MAE {f(h.get('mae_before'))} -> {f(h.get('mae_after'))}; improvement {f(-h['dmae'] if h.get('dmae') is not None else None)} "
        f"(95% CI {ci(h.get('gain_ci'))}, team-game bootstrap; smallest detectable {f(h.get('mde'))}); "
        f"bias {f(h.get('bias_before'))} -> {f(h.get('bias_after'))}.",
        "",
        f"**Verdict:** {res['verdict']}.",
    ]
    return "\n".join(lines) + "\n"


def write(results, path=absence.COEFFS_PATH):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    for r in results:
        if "error" in r:
            continue
        key = r["sport"] + ("_fresh" if r.get("variant") == "new absences" else "")
        data[key] = {
            "alpha_same": round(r["alpha_same"], 4), "alpha_other": round(r["alpha_other"], 4),
            "gamma_sd": round(r["gamma_sd"], 4), "cap": r["cap"], "ceiling": r["ceiling"],
            "n_train": r["n_absence_rows"], "fitted_at": datetime.now(timezone.utc).date().isoformat(),
            "train_seasons": r["train_seasons"], "test_season": r["test_season"],
            "heldout": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r["heldout"].items()},
            "verdict": r["verdict"],
        }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", action="append", choices=sorted(SPORTS), help="repeatable; default both")
    ap.add_argument("--test-season", type=int)
    ap.add_argument("--write", action="store_true", help="save the fitted coefficients to core/absence_coeffs.json")
    args = ap.parse_args(argv)
    from database.db_updater import SessionLocal
    db = SessionLocal()
    results = []
    try:
        for sport in args.sport or ["nba", "nfl"]:
            load = nba_rows if sport == "nba" else nfl_rows
            results.append(run(load(db), sport, args.test_season, "all absences"))
            # Measured 3 Nov 2026: "all absences" fit well on minutes but made
            # NBA projections worse - most absences are ongoing, so recent
            # form already has them. The new-absences-only fit is the follow-up.
            results.append(run(load(db, fresh_only=True), sport, args.test_season, "new absences"))
    finally:
        db.close()
    text = "## Teammates-out model (item 27b)\n\n" + "\n".join(report(r) for r in results)
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    if args.write:
        write(results)
        print(f"wrote {absence.COEFFS_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
