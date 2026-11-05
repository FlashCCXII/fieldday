#!/usr/bin/env python3
"""
NFL teammates-out study, run to the fixed plan in docs/ABSENCE-ANALYSIS-PLAN.md.

    python analysis/nfl_absence_study.py                 # everything
    python analysis/nfl_absence_study.py --no-pbp        # skip the play-by-play test

It answers, in order, whether an effect is absent, offset by team volume,
hidden by replacements, or diluted by pooling, and only then scores the two
pre-registered variants:

  1. event counts      absentee tier (WR1/WR2/TE1/RB1/QB1) x absence-game number
  2. power             per slice: clusters, SE, minimum detectable effect
  3. team volume       pass attempts and targets on tier-out dummies, with
                       spread / total / home / opponent pass D / pace / QB
                       change, team-season fixed effects, game-cluster bootstrap
  4. neutral script    the same, on the 1st/2nd-down pass rate at win
                       probability 0.2-0.8 (nflverse play-by-play)
  5. replacements      share of team targets to players with no history
  6. variants          V1 share, V2 share x volume, vs V0 (own prior average),
                       walk-forward by season, Poisson deviance on targets,
                       cluster bootstrap, decision rule from the plan

Everything about a game is computed from the team's PRIOR games that season.
Absences come from the box score (who actually played) - best case.
"""
import argparse
import math
import os
import random
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# One definition of tiers and roles for the study AND the engine (football/tiered.py).
from football.tiered import active as _active, tiers_and_roles as _tiers  # noqa: E402

WINDOW, MIN_PRIOR = 6, 3
SHARE_TIERS = ("WR1", "WR2", "TE1", "RB1")
TIERS = SHARE_TIERS + ("QB1",)
ROLES = ("WR1", "WR2", "WR3", "TE1", "RB1", "other")
SHRINK_N = 30
BOOT = 2000
REG_BOOT = 500
LOWER_Q = 0.025          # one-sided 97.5% (Bonferroni over two variants)
MDE_Z = 2.8              # 80% power, one-sided alpha 0.025
UNDERPOWERED_TARGETS = 0.5


# --- load --------------------------------------------------------------------------

def load(db):
    """-> ({team: [game dict, ...] sorted}, {player: position})"""
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats as S, NFLTeam, NFLTeamGameStats as TS
    pos = dict(db.query(NFLPlayer.id, NFLPlayer.position))
    games = {g.id: g for g in db.query(NFLGame).filter(NFLGame.home_score.isnot(None))}
    abbr_of = dict(db.query(NFLTeam.id, NFLTeam.team_abbr))
    pya = {(gid, abbr_of.get(tid)): float(v or 0) for gid, tid, v in
           db.query(TS.game_id, TS.team_id, TS.passing_yards_allowed)}
    players = defaultdict(dict)
    for gid, pid, team, tgt, rush, pas, snaps in db.query(S.game_id, S.player_id, S.team_abbr, S.targets,
                                                          S.rushing_attempts, S.pass_attempts, S.offense_snaps):
        if gid in games and team:
            players[(gid, team)][pid] = {"tgt": tgt or 0, "rush": rush or 0, "pass": pas or 0, "snaps": snaps or 0}
    team_games = defaultdict(list)
    for (gid, team), pl in players.items():
        g = games[gid]
        home = g.home_team_abbr == team
        spread = g.spread_line if g.spread_line is not None else None
        team_games[team].append({
            "season": g.season, "week": g.week or 0, "game": gid, "team": team,
            "opp": g.away_team_abbr if home else g.home_team_abbr, "home": home,
            "spread": None if spread is None else (spread if home else -spread), "total": g.total_line,
            "pass_yds_allowed": pya.get((gid, team)), "players": pl,
        })
    for v in team_games.values():
        v.sort(key=lambda x: (x["season"], x["week"]))
    return team_games, pos


# --- frame ---------------------------------------------------------------------------

def _absence_number(games, i, pid):
    n = 1
    j = i - 1
    while j >= 0 and games[j]["season"] == games[i]["season"]:
        a = games[j]["players"].get(pid)
        if a and _active(a):
            break
        n += 1
        j -= 1
    return n


def frame(team_games, pos):
    """-> (team rows, recipient rows). One team row per team-game; recipient rows per pass catcher who played."""
    team_rows, rec_rows = [], []
    for team, games in team_games.items():
        for i, g in enumerate(games):
            prior = [x for x in games[max(0, i - WINDOW):i] if x["season"] == g["season"]]
            if len(prior) < MIN_PRIOR:
                continue
            tiers, roles = _tiers(prior, pos)
            now = {pid for pid, a in g["players"].items() if _active(a)}
            out = {t: _absence_number(games, i, p) for t, p in tiers.items() if p not in now}
            n = len(prior)
            team_tgt_prior = sum(a["tgt"] for x in prior for a in x["players"].values())
            T0 = team_tgt_prior / n
            pace0 = sum(a["pass"] + a["rush"] for x in prior for a in x["players"].values()) / n
            tgt_now = sum(a["tgt"] for a in g["players"].values())
            seen = {pid for x in prior for pid, a in x["players"].items() if _active(a)}
            low_hist = sum(a["tgt"] for pid, a in g["players"].items() if pid not in seen)
            qb_now = max(g["players"].items(), key=lambda kv: kv[1]["pass"], default=(None, None))[0]
            qb_change = bool(tiers.get("QB1")) and qb_now != tiers.get("QB1")
            opp_prior = None
            opp_games = team_games.get(g["opp"], [])
            vals = [x["pass_yds_allowed"] for x in opp_games
                    if x["season"] == g["season"] and x["week"] < g["week"] and x["pass_yds_allowed"] is not None]
            if vals:
                opp_prior = sum(vals) / len(vals)
            team_rows.append({
                "season": g["season"], "week": g["week"], "team": team, "game": g["game"],
                "y_pass": sum(a["pass"] for a in g["players"].values()), "y_tgt": tgt_now, "T0": T0,
                "pace0": pace0, "spread": g["spread"], "total": g["total"], "home": 1.0 if g["home"] else 0.0,
                "opp_def": opp_prior, "qb_change": 1.0 if qb_change else 0.0, "out": out,
                "low_hist_share": low_hist / tgt_now if tgt_now else 0.0,
            })
            for pid in now:
                if pos.get(pid) not in ("WR", "TE", "RB", "FB"):
                    continue
                played_prior = [x["players"][pid]["tgt"] for x in prior if pid in x["players"] and _active(x["players"][pid])]
                if not played_prior or T0 <= 0:
                    continue
                V0 = sum(played_prior) / len(played_prior)
                rec_rows.append({
                    "season": g["season"], "team": team, "game": g["game"], "player": pid,
                    "role": roles.get(pid, "other"), "y": g["players"][pid]["tgt"], "V0": V0, "T0": T0,
                    "s": V0 / T0, "team_tgt_now": tgt_now,
                    "out": {t: k for t, k in out.items() if t in SHARE_TIERS and tiers.get(t) != pid},
                    "qb_change": qb_change,
                })
    return team_rows, rec_rows


# --- stats helpers ------------------------------------------------------------------

def deviance(y, mu):
    mu = max(mu, 0.05)
    return 2 * ((y * math.log(y / mu) if y > 0 else 0.0) - (y - mu))


def _pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(q * (len(v) - 1))))] if v else float("nan")


def _mean(v):
    return sum(v) / len(v) if v else float("nan")


def cluster_boot(values_by_cluster, reps=BOOT, seed=0):
    """values_by_cluster: list of lists -> bootstrap distribution of the row mean."""
    rng = random.Random(seed)
    k = len(values_by_cluster)
    out = []
    for _ in range(reps if k > 1 else 0):
        tot = cnt = 0.0
        for _ in range(k):
            c = values_by_cluster[rng.randrange(k)]
            tot += sum(c)
            cnt += len(c)
        out.append(tot / cnt if cnt else 0.0)
    return out


def _phase(n):
    return "new" if n == 1 else "ongoing"


def _bucket(n):
    return "1" if n == 1 else "2" if n == 2 else "3+"


# --- 1. events ------------------------------------------------------------------------

def event_counts(team_rows):
    c = Counter()
    for r in team_rows:
        for t, n in r["out"].items():
            c[(t, _bucket(n))] += 1
    return c


# --- 3/4. fixed-effects regression ---------------------------------------------------------

def fe_regression(rows, ycol, reps=REG_BOOT, seed=0):
    """y on tier-out dummies + controls, team-season fixed effects, game-cluster bootstrap."""
    import numpy as np
    xcols = [f"{t}_out" for t in SHARE_TIERS] + ["qb_change", "spread", "total", "home", "opp_def", "pace0"]
    use = [r for r in rows if r.get(ycol) is not None]
    if len(use) < 50:
        return None
    means = {c: _mean([r[c] for r in use if r.get(c) is not None]) for c in ("spread", "total", "opp_def")}
    def xrow(r):  # noqa: E306
        d = {f"{t}_out": 1.0 if t in r["out"] else 0.0 for t in SHARE_TIERS}
        for c in ("qb_change", "home", "pace0"):
            d[c] = float(r[c])
        for c in ("spread", "total", "opp_def"):
            d[c] = float(r[c]) if r.get(c) is not None else means[c]
        return [d[c] for c in xcols]
    X = np.array([xrow(r) for r in use])
    y = np.array([float(r[ycol]) for r in use])
    groups = defaultdict(list)
    for i, r in enumerate(use):
        groups[(r["team"], r["season"])].append(i)
    Xd, yd = X.copy(), y.copy()
    for idx in groups.values():
        Xd[idx] -= X[idx].mean(axis=0)
        yd[idx] -= y[idx].mean()
    def fit(ix):  # noqa: E306
        b, *_ = np.linalg.lstsq(Xd[ix], yd[ix], rcond=None)
        return b
    coef = fit(np.arange(len(use)))
    clusters = defaultdict(list)
    for i, r in enumerate(use):
        clusters[r["game"]].append(i)
    keys = list(clusters)
    rng = random.Random(seed)
    boots = []
    for _ in range(reps):
        ix = np.array([i for _ in keys for i in clusters[keys[rng.randrange(len(keys))]]])
        boots.append(fit(ix))
    boots = np.array(boots)
    counts = {f"{t}_out": int(sum(1 for r in use if t in r["out"])) for t in SHARE_TIERS}
    return {c: {"coef": float(coef[j]), "lo": float(np.percentile(boots[:, j], 2.5)),
                "hi": float(np.percentile(boots[:, j], 97.5)), "n_events": counts.get(c)}
            for j, c in enumerate(xcols)} | {"_n": len(use), "_mean_y": float(y.mean())}


def neutral_pass_rates(seasons):
    """{(season, week, team): neutral-script pass rate} from nflverse play-by-play, or {} if unavailable."""
    try:
        import nfl_data_py as nfl
        pbp = nfl.import_pbp_data(sorted(seasons), columns=["season", "week", "posteam", "down", "wp", "pass", "play_type", "qtr"],
                                  downcast=True, include_participation=False)
    except Exception as exc:  # noqa: BLE001
        print(f"  (play-by-play unavailable: {type(exc).__name__}: {exc})")
        return {}
    pbp = pbp[pbp["down"].isin([1, 2]) & pbp["wp"].between(0.2, 0.8) & pbp["play_type"].isin(["pass", "run"])
              & (pbp["qtr"] <= 4)]
    rates = pbp.groupby(["season", "week", "posteam"])["pass"].mean()
    return {(int(s), int(w), t): float(v) for (s, w, t), v in rates.items()}


# --- 5. replacements --------------------------------------------------------------------------

def replacement_accounting(team_rows, seed=0):
    new = [r for r in team_rows if any(t in SHARE_TIERS and n == 1 for t, n in r["out"].items())]
    none = [r for r in team_rows if not r["out"]]
    if not new or not none:
        return None
    diff = _mean([r["low_hist_share"] for r in new]) - _mean([r["low_hist_share"] for r in none])
    rng = random.Random(seed)
    boots = []
    for _ in range(BOOT):
        a = [new[rng.randrange(len(new))]["low_hist_share"] for _ in new]
        b = [none[rng.randrange(len(none))]["low_hist_share"] for _ in none]
        boots.append(_mean(a) - _mean(b))
    return {"absence_share": _mean([r["low_hist_share"] for r in new]), "normal_share": _mean([r["low_hist_share"] for r in none]),
            "diff": diff, "lo": _pct(boots, 0.025), "hi": _pct(boots, 0.975), "n_absence": len(new)}


# --- 6. variants -----------------------------------------------------------------------------

def _shrunk(vals):
    return _mean(vals) * len(vals) / (len(vals) + SHRINK_N) if vals else 0.0


def learn(team_rows, rec_rows):
    """Partially pooled share and volume effects from TRAINING rows (single absentee only)."""
    ctrl_share = defaultdict(list)
    eff_share = defaultdict(list)
    for r in rec_rows:
        if not r["team_tgt_now"]:
            continue
        d = r["y"] / r["team_tgt_now"] - r["s"]
        if not r["out"]:
            ctrl_share[r["role"]].append(d)
        elif len(r["out"]) == 1:
            (t, n), = r["out"].items()
            eff_share[(t, r["role"], _phase(n))].append(d)
    ctrl = {k: _mean(v) for k, v in ctrl_share.items()}
    d_share = {k: _shrunk([x - ctrl.get(k[1], 0.0) for x in v]) for k, v in eff_share.items()}
    ctrl_vol = [r["y_tgt"] - r["T0"] for r in team_rows if not r["out"]]
    base_vol = _mean(ctrl_vol) if ctrl_vol else 0.0
    eff_vol = defaultdict(list)
    for r in team_rows:
        share_out = {t: n for t, n in r["out"].items() if t in SHARE_TIERS}
        if len(share_out) == 1:
            (t, n), = share_out.items()
            eff_vol[(t, _phase(n))].append(r["y_tgt"] - r["T0"] - base_vol)
    d_vol = {k: _shrunk(v) for k, v in eff_vol.items()}
    return {"share": d_share, "vol": d_vol, "n_share": {k: len(v) for k, v in eff_share.items()},
            "n_vol": {k: len(v) for k, v in eff_vol.items()}}


def predict(r, eff):
    gain = sum(eff["share"].get((t, r["role"], _phase(n)), 0.0) for t, n in r["out"].items())
    vol = sum(eff["vol"].get((t, _phase(n)), 0.0) for t, n in r["out"].items())
    s = max(0.0, r["s"] + gain)
    return {"V0": r["V0"], "V1": max(0.05, s * r["T0"]), "V2": max(0.05, s * max(1.0, r["T0"] + vol))}


def walk_forward(team_rows, rec_rows):
    seasons = sorted({r["season"] for r in rec_rows})
    scored = []
    for S in seasons[2:]:
        eff = learn([r for r in team_rows if r["season"] < S], [r for r in rec_rows if r["season"] < S])
        for r in rec_rows:
            if r["season"] == S and r["out"]:
                scored.append({**r, **predict(r, eff)})
    return scored, seasons[2:]


def score(rows, variant, seed=0):
    if not rows:
        return {"n": 0}
    by = defaultdict(list)
    mae0 = mae1 = 0.0
    for r in rows:
        d = deviance(r["y"], r["V0"]) - deviance(r["y"], r[variant])
        by[(r["team"], r["game"])].append(d)
        mae0 += abs(r["y"] - r["V0"])
        mae1 += abs(r["y"] - r[variant])
    clusters = list(by.values())
    boots = cluster_boot(clusters, seed=seed)
    mean = _mean([d for c in clusters for d in c])
    se = (sum((b - _mean(boots)) ** 2 for b in boots) / max(1, len(boots) - 1)) ** 0.5 if boots else float("nan")
    # Same for MAE, in targets, so "underpowered" can be judged in plain units.
    mae_by = defaultdict(list)
    for r in rows:
        mae_by[(r["team"], r["game"])].append(abs(r["y"] - r["V0"]) - abs(r["y"] - r[variant]))
    mb = cluster_boot(list(mae_by.values()), seed=seed + 1)
    mae_se = (sum((b - _mean(mb)) ** 2 for b in mb) / max(1, len(mb) - 1)) ** 0.5 if mb else float("nan")
    return {"n": len(rows), "clusters": len(clusters), "dev_gain": mean, "lo95": _pct(boots, 0.025),
            "hi95": _pct(boots, 0.975), "lower_one_sided": _pct(boots, LOWER_Q), "se": se, "mde_dev": MDE_Z * se,
            "mae_before": mae0 / len(rows), "mae_after": mae1 / len(rows), "mde_targets": MDE_Z * mae_se}


def decide(res):
    if not res.get("n"):
        return "no events"
    if res["mde_targets"] > UNDERPOWERED_TARGETS:
        return f"underpowered (could only detect a {res['mde_targets']:.2f}-target change) - no conclusion"
    if res["lower_one_sided"] > 0:
        return "PASSES the plan's rule"
    return "fails the plan's rule - stays off"


# --- report ------------------------------------------------------------------------------------

def run(team_rows, rec_rows, neutral=None):
    out = {"events": event_counts(team_rows), "volume_pass": fe_regression(team_rows, "y_pass"),
           "volume_tgt": fe_regression(team_rows, "y_tgt"), "replacements": replacement_accounting(team_rows)}
    if neutral:
        rows = [dict(r, neutral=neutral.get((r["season"], r["week"], r["team"]))) for r in team_rows]
        out["neutral"] = fe_regression(rows, "neutral")
    scored, test_seasons = walk_forward(team_rows, rec_rows)
    out["test_seasons"] = test_seasons
    primary = [r for r in scored if any(n == 1 for n in r["out"].values())]
    secondary = [r for r in scored if r["out"] and all(n > 1 for n in r["out"].values())]
    out["variants"] = {(sl, v): score(rows, v) for sl, rows in (("primary: game 1", primary), ("secondary: game 2+", secondary))
                       for v in ("V1", "V2")}
    return out


def report(res) -> str:
    f = lambda v, d=3: "-" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.{d}f}"  # noqa: E731
    L = ["## NFL teammates out - study to the fixed plan (docs/ABSENCE-ANALYSIS-PLAN.md)",
         "Absences from box scores (best case). Everything before each game uses only earlier games that season.", "",
         "### 1. Events (team-games) by absentee tier and absence-game number", "",
         "| tier | game 1 | game 2 | game 3+ |", "|---|---|---|---|"]
    for t in TIERS:
        L.append(f"| {t} | " + " | ".join(str(res["events"].get((t, b), 0)) for b in ("1", "2", "3+")) + " |")
    for key, title in (("volume_pass", "team pass attempts"), ("volume_tgt", "team targets"), ("neutral", "neutral-script pass rate")):
        reg = res.get(key)
        L += ["", f"### {'3' if key != 'neutral' else '4'}. {title} (team-season fixed effects, game-cluster bootstrap)"]
        if not reg:
            L.append("Not run (no data)." if key == "neutral" else "Not enough rows.")
            continue
        L += [f"n={reg['_n']:,} team-games, mean {f(reg['_mean_y'])}.", "", "| term | effect | 95% CI | events |", "|---|---|---|---|"]
        for c, v in reg.items():
            if c.startswith("_"):
                continue
            L.append(f"| {c} | {f(v['coef'])} | [{f(v['lo'])}, {f(v['hi'])}] | {v['n_events'] if v['n_events'] is not None else ''} |")
    rep = res.get("replacements")
    L += ["", "### 5. Targets to players with no history in the window"]
    L.append("Not enough data." if not rep else
             f"Game 1 of a top-tier absence: {f(rep['absence_share'] * 100, 1)}% of team targets vs {f(rep['normal_share'] * 100, 1)}% "
             f"normally (difference {f(rep['diff'] * 100, 1)} points, 95% CI [{f(rep['lo'] * 100, 1)}, {f(rep['hi'] * 100, 1)}], "
             f"n={rep['n_absence']}).")
    L += ["", f"### 2 + 6. Variants vs V0 (walk-forward, scored seasons {res['test_seasons']})", "",
          "| slice | variant | rows | team-games | deviance gain | 95% CI | one-sided lower | MDE (deviance) | MAE before -> after | MDE (targets) | decision |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for (sl, v), s in res["variants"].items():
        if not s.get("n"):
            L.append(f"| {sl} | {v} | 0 | | | | | | | | no events |")
            continue
        L.append(f"| {sl} | {v} | {s['n']:,} | {s['clusters']:,} | {f(s['dev_gain'], 4)} | [{f(s['lo95'], 4)}, {f(s['hi95'], 4)}] | "
                 f"{f(s['lower_one_sided'], 4)} | {f(s['mde_dev'], 4)} | {f(s['mae_before'])} -> {f(s['mae_after'])} | "
                 f"{f(s['mde_targets'], 2)} | {decide(s) if 'primary' in sl else '(secondary)'} |")
    return "\n".join(L) + "\n"


def _ser(eff):
    from football.tiered import key_share, key_vol
    return {"share": {key_share(*k): round(v, 5) for k, v in eff["share"].items()},
            "vol": {key_vol(*k): round(v, 4) for k, v in eff["vol"].items()}}


def latest_effects(team_rows, rec_rows) -> dict:
    """One set trained on everything given (the shadow test's frozen set)."""
    return _ser(learn(team_rows, rec_rows))


def effects_json(team_rows, rec_rows) -> dict:
    """
    Coefficients for the engine's "tiered" mode (football/tiered.py): one set
    per season S trained only on seasons before S (for backtests), plus
    "latest" trained on everything (live).
    """
    ser = _ser
    seasons = sorted({r["season"] for r in rec_rows})
    by_season = {}
    for S in seasons[2:] + [seasons[-1] + 1] if seasons else []:
        train_t = [r for r in team_rows if r["season"] < S]
        train_r = [r for r in rec_rows if r["season"] < S]
        if train_r:
            by_season[str(S)] = ser(learn(train_t, train_r))
    return {"by_season": by_season, "latest": ser(learn(team_rows, rec_rows)), "shrink_n": SHRINK_N,
            "seasons": seasons}


def write_effects(payload, path=None):
    import json
    from core import absence
    path = path or absence.COEFFS_PATH
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    data["nfl_tiered"] = payload
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    absence.reload()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-pbp", action="store_true", help="skip the neutral-script test (needs nflverse play-by-play)")
    ap.add_argument("--write", action="store_true",
                    help="save per-season V2 coefficients to core/absence_coeffs.json for the engine test")
    args = ap.parse_args(argv)
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        team_games, pos = load(db)
    finally:
        db.close()
    team_rows, rec_rows = frame(team_games, pos)
    neutral = {} if args.no_pbp else neutral_pass_rates({r["season"] for r in team_rows})
    text = report(run(team_rows, rec_rows, neutral))
    print(text)
    if args.write:
        write_effects(effects_json(team_rows, rec_rows))
        print("wrote nfl_tiered coefficients")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
