#!/usr/bin/env python3
"""
Opponent by position, NFL-style (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered 1 Dec 2026).

    DATABASE_URL=sqlite:////tmp/fieldday.sqlite python analysis/opponent_position_test.py --league nhl --out /tmp/opp_nhl.json
    ... --league mlb / wnba, then:
    python analysis/opponent_position_test.py --report /tmp/opp_nhl.json /tmp/opp_mlb.json /tmp/opp_wnba.json

Fixed before running (the plan):
  V0        live: what the opponent allowed per stat to the whole side, last 10, flat
  V1        what it allowed to the subject's position bucket, last 6, weights halving every 3,
            shrunk n/(n+6), capped +-15%
  sample    3,000 random player-games per league (seed 0) since 2025-06-01 with a real
            workload (NHL TOI >= 10, goalies >= 40; MLB batter PA >= 3, starting pitcher
            BF >= 15; WNBA minutes >= 15) and 5+ earlier games
  markets   NHL SHOTS_ON_GOAL, POINTS, SAVES; MLB HITS, TOTAL_BASES, PITCHER_STRIKEOUTS;
            WNBA POINTS, REBOUNDS, ASSISTS
  metric    (|a - V0| - |a - V1|) / s_market; 2,000 team-game cluster resamples; MDE 2.8 x SE
  rule      per league: lower bound > 0 AND calibration not worse by > 1 point
            CFB / soccer: V1 only if it passes in at least 2 of the 3
"""
import argparse
import json
import math
import os
import random
import sys
from collections import defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SINCE = date(2025, 6, 1)
N_SAMPLE = 3000
MARKETS = {"nhl": {"skater": ("SHOTS_ON_GOAL", "POINTS"), "goalie": ("SAVES",)},
           "mlb": {"batter": ("HITS", "TOTAL_BASES"), "pitcher": ("PITCHER_STRIKEOUTS",)},
           "wnba": {"player": ("POINTS", "REBOUNDS", "ASSISTS")}}
BOOT = 2000
MDE_LIMIT = 0.02
CAL_TOLERANCE = 1.0
OFFSETS = (-1.5, -1.0, -0.5, 0.5, 1.0, 1.5)


def workload_ok(league, group, st, usage, starter) -> bool:
    st = st or {}
    if league == "nhl":
        return (usage or 0) >= (40 if group == "goalie" else 10)
    if league == "mlb":
        if group == "pitcher":
            return bool(starter) and (st.get("p_battersFaced") or 0) >= 15
        return (st.get("plateAppearances") or 0) >= 3
    if league == "wnba":
        return (usage or 0) >= 15
    return False


def sample(db, league, n=N_SAMPLE, seed=0):
    from gamelines import props
    from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat as S
    rows = (db.query(S.id, S.player_id, S.team_id, S.usage, S.starter, S.stats, LeaguePlayer.position,
                     LeagueGame.id, LeagueGame.game_date, LeagueGame.home_team_id, LeagueGame.away_team_id)
            .join(LeagueGame, LeagueGame.id == S.game_id).join(LeaguePlayer, LeaguePlayer.id == S.player_id)
            .filter(S.league == league, LeagueGame.home_score.isnot(None), LeagueGame.game_date >= SINCE).all())
    ok = []
    for sid, pid, tid, usage, starter, stats, pos, gid, gdate, home, away in rows:
        groups = props.group_of(league, pos)
        g = groups[0] if groups else None
        if g in MARKETS[league] and workload_ok(league, g, stats, usage, starter):
            ok.append((sid, pid, tid, g, stats, gid, gdate, away if tid == home else home))
    ok.sort()
    rng = random.Random(seed)
    picked = rng.sample(ok, min(n, len(ok)))
    picked.sort(key=lambda r: r[6])                       # by date: opponent tables are cached per day
    return picked


def collect(db, league, picked, log=print):
    from gamelines import props
    out = []
    for i, (sid, pid, tid, group, stats, gid, gdate, opp) in enumerate(picked):
        for mkey in MARKETS[league][group]:
            spec = props.market(league, mkey)
            actual = props.value(spec, stats or {})
            if actual is None:
                continue
            p0 = props.project(db, league, pid, mkey, opp, as_of=gdate, opp_mode="team", context=False)
            p1 = props.project(db, league, pid, mkey, opp, as_of=gdate, opp_mode="position", context=False)
            if not p0 or not p1 or p0["games"] < 5:
                continue
            out.append({"cluster": [league, tid, gid], "market": mkey, "actual": float(actual),
                        "m0": p0["mean"], "v0": p0["var"], "m1": p1["mean"], "v1": p1["var"]})
        if i and i % 500 == 0:
            log(f"  {league}: {i}/{len(picked)} player-games")
    return out


def cal_error(rows, league, which):
    from gamelines import props
    bins = defaultdict(lambda: [0, 0])
    for r in rows:
        spec = props.market(league, r["market"])
        mean, var = r["m" + which], r["v" + which]
        sd = math.sqrt(max(var, 1e-9))
        for k in OFFSETS:
            line = round((mean + k * sd) * 2) / 2
            if line < 0.5:
                continue
            line = math.floor(line) + 0.5 if line == math.floor(line) else line     # half-point lines only
            p = props.over_prob(spec, mean, var, line)
            b = min(9, max(0, int(p * 10)))
            bins[b][0] += 1
            bins[b][1] += r["actual"] > line
    n = sum(v[0] for v in bins.values())
    return sum(abs(v[1] / v[0] * 100 - (b * 10 + 5)) * v[0] for b, v in bins.items() if v[0]) / max(1, n)


def evaluate(rows, league, seed=0, boot=BOOT):
    if not rows:
        return {"n": 0}
    scale = defaultdict(list)
    for r in rows:
        scale[r["market"]].append(abs(r["actual"] - r["m0"]))
    s = {m: (sum(v) / len(v)) or 1.0 for m, v in scale.items()}
    by = defaultdict(list)
    for r in rows:
        by[tuple(r["cluster"])].append((abs(r["actual"] - r["m0"]) - abs(r["actual"] - r["m1"])) / s[r["market"]])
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
    gains = [g for c in clusters for g in c]
    by_market = {}
    for m in s:
        mr = [r for r in rows if r["market"] == m]
        by_market[m] = {"n": len(mr), "mae0": sum(abs(r["actual"] - r["m0"]) for r in mr) / len(mr),
                        "mae1": sum(abs(r["actual"] - r["m1"]) for r in mr) / len(mr)}
    return {"n": len(rows), "clusters": len(clusters), "gain": sum(gains) / len(gains),
            "lo95": draws[int(0.025 * (len(draws) - 1))], "hi95": draws[int(0.975 * (len(draws) - 1))],
            "mde": 2.8 * se, "cal0": cal_error(rows, league, "0"), "cal1": cal_error(rows, league, "1"),
            "by_market": by_market}


def passes(r) -> bool:
    return bool(r.get("n")) and r["lo95"] > 0 and r["cal1"] - r["cal0"] <= CAL_TOLERANCE


def report(results: dict) -> str:
    f = lambda v, d=3: "-" if v is None else f"{v:+.{d}f}"  # noqa: E731
    L = ["## Opponent by position, NFL-style (docs/ABSENCE-ANALYSIS-PLAN.md)", "",
         "| league | rows | team-games | improvement (scaled) | 95% CI | MDE | calErr V0 -> V1 | decision |",
         "|---|---|---|---|---|---|---|---|"]
    passed = 0
    for lg, r in results.items():
        if not r.get("n"):
            L.append(f"| {lg} | 0 | | | | | | no data |")
            continue
        ok = passes(r)
        passed += ok
        why = "V1 replaces V0" if ok else ("underpowered - V0 stays" if r["mde"] > MDE_LIMIT else "V0 stays")
        L.append(f"| {lg} | {r['n']:,} | {r['clusters']:,} | {f(r['gain'])} | [{f(r['lo95'])}, {f(r['hi95'])}] | "
                 f"{r['mde']:.3f} | {r['cal0']:.2f} -> {r['cal1']:.2f} | {why} |")
    L += ["", f"CFB and soccer: V1 {'ON' if passed >= 2 else 'not on'} ({passed} of {len(results)} tested leagues passed; "
              "the rule needs 2).", "", "By market (MAE V0 -> V1):", ""]
    for lg, r in results.items():
        for m, x in (r.get("by_market") or {}).items():
            L.append(f"- {lg} {m}: {x['mae0']:.3f} -> {x['mae1']:.3f} (n={x['n']:,})")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--league", choices=sorted(MARKETS))
    ap.add_argument("--out")
    ap.add_argument("--report", nargs="*")
    ap.add_argument("--part", type=int, default=0, help="run one slice of the (fixed) sample: 0..parts-1")
    ap.add_argument("--parts", type=int, default=1, help="split the sample into this many contiguous slices")
    args = ap.parse_args(argv)
    if args.report:
        merged = defaultdict(list)
        for path in args.report:                    # parts of one league merge
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
            merged[d["league"]] += d["rows"]
        results = {lg: evaluate(rows, lg) for lg, rows in merged.items()}
        text = report(results)
        print(text)
        summary = os.getenv("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        return 0
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        picked = sample(db, args.league)
        size = -(-len(picked) // args.parts)
        rows = collect(db, args.league, picked[args.part * size:(args.part + 1) * size])
    finally:
        db.close()
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"league": args.league, "rows": rows}, fh)
    print(f"{args.league}: {len(rows)} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
