#!/usr/bin/env python3
"""
CFB and soccer in Top Picks: calibration check (docs/ABSENCE-ANALYSIS-PLAN.md, pre-registered 2 Dec 2026).

    DATABASE_URL=sqlite:////tmp/fieldday.sqlite python analysis/picks_calibration_check.py --group cfb --out /tmp/cal_cfb.json
    ... --group soccer / nhl, then:
    python analysis/picks_calibration_check.py --report /tmp/cal_cfb.json /tmp/cal_soccer.json /tmp/cal_nhl.json

Fixed before running (the plan):
  replay    the live _gamelines_top_picks rules as of each settled game: primary players (usage
            rank over the team's last 10 games, props.PRIMARY) who appeared, the V0 projection
            with 5+ earlier games, line = last-10 average to the half point, gap >= 0.15 sd,
            calibrated probability 52-85 on an offered side; nothing recorded = 0
  sample    up to 3,000 random primary player-games per group (seed 0): CFB from 2024-08-01,
            soccer (six competitions pooled) all, NHL from 2025-10-01
  metric    overconfidence = mean claimed probability - hit rate, in points; delta = group - NHL
  boot      2,000 team-game resamples per group, independently; 95% CI, MDE 2.8 x SE
  rule      CFB / soccer go into Top Picks if the upper 95% bound of delta <= 5 points;
            otherwise off, reported as underpowered if the MDE is above 5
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

from gamelines.soccer_identity import SOCCER_LEAGUES  # noqa: E402

GROUPS = {"cfb": ("cfb",), "soccer": SOCCER_LEAGUES, "nhl": ("nhl",)}
SHOTS = ("SHOTS", "SHOTS_ON_TARGET")
PICK_MARKETS = {"cfb": {"passer": ("PASSING_YARDS",), "rusher": ("RUSHING_YARDS",),
                        "receiver": ("RECEIVING_YARDS", "RECEPTIONS")},
                "soccer": {"forward": SHOTS, "midfielder": SHOTS, "defender": SHOTS, "keeper": ("SAVES",)},
                "nhl": {"skater": ("SHOTS_ON_GOAL", "POINTS"), "goalie": ("SAVES",)}}    # main.GAMELINES_PICK_MARKETS
# The extra-markets check (pre-registered 2 Dec 2026, after the first): seven decisions, one per market.
PASSING = ("PASSES", "TACKLES")
EXTRA_MARKETS = {"cfb": {"passer": ("PASS_ATTEMPTS", "PASS_COMPLETIONS", "PASSING_TDS"),
                         "rusher": ("RUSHING_ATTEMPTS", "RUSH_REC_YARDS")},
                 "soccer": {"midfielder": PASSING, "defender": PASSING}}
EXTRA_DECISIONS = 7
BOOT_EXTRA = 5000
SINCE = {"cfb": date(2024, 8, 1), "soccer": None, "nhl": date(2025, 10, 1)}
N_SAMPLE = 3000
BOOT = 2000
MARGIN = 5.0                 # points of extra overconfidence allowed vs NHL
# As main.py has them (2 Dec 2026). Not imported: importing main runs migrations on the snapshot.
MIN_GAP_SDS = 0.15           # TOP_PICK_MIN_GAP_SDS
MAX_PROBABILITY = 85         # TOP_PICK_MAX_PROBABILITY
BINS = ((52, 59), (60, 64), (65, 69), (70, 74), (75, 79), (80, 85))


def sample(db, group, n=N_SAMPLE, seed=0, markets=None):
    """Primary player-games, as the live roster ranks them, from the club's last 10 games before each one."""
    from gamelines import props
    from gamelines.models import LeagueGame as G, LeaguePlayer as P, LeaguePlayerGameStat as S, LeagueTeam
    leagues = GROUPS[group]
    club = {tid: (ext if group == "soccer" and ext else tid)
            for tid, ext in db.query(LeagueTeam.id, LeagueTeam.ext_id).filter(LeagueTeam.league.in_(leagues))}
    rows = (db.query(S.id, S.player_id, S.team_id, S.game_id, S.usage, S.league, G.game_date, G.season,
                     G.home_team_id, G.away_team_id, P.position)
            .join(G, G.id == S.game_id).join(P, P.id == S.player_id)
            .filter(S.league.in_(leagues), G.home_score.isnot(None)).all())
    in_game = defaultdict(list)                      # (club, game) -> rows
    games_of = defaultdict(dict)                     # club -> {game: (date, season)}
    for r in rows:
        c = club.get(r.team_id, r.team_id)
        in_game[(c, r.game_id)].append(r)
        games_of[c][r.game_id] = (r.game_date, r.season)
    limits = props.PRIMARY[leagues[0]]
    wanted = markets or PICK_MARKETS[group]
    since = SINCE[group]
    ok = []
    for c, gm in games_of.items():
        order = sorted(gm.items(), key=lambda kv: (kv[1][0], kv[0]))
        for i, (gid, (gdate, season)) in enumerate(order):
            if since and gdate < since:
                continue
            prev = [(g2, s2) for g2, (d2, s2) in order[:i] if d2 < gdate][-props.ROSTER_GAMES:]
            if not prev:
                continue
            score, pos_of = defaultdict(float), {}
            for g2, s2 in prev:
                w = 1.0 if s2 == season else props.PREV_SEASON_WEIGHT
                for r in in_game[(c, g2)]:
                    score[r.player_id] += w * float(r.usage or 0)
                    pos_of[r.player_id] = r.position
            by_group = defaultdict(list)
            for pid, s in score.items():
                groups = props.group_of(leagues[0], pos_of[pid])
                by_group[groups[0] if groups else "other"].append((-s, pid))
            primary = {}
            for g, members in by_group.items():
                for rank, (_, pid) in enumerate(sorted(members), start=1):
                    if rank <= limits.get(g, 0):
                        primary[pid] = g
            for r in in_game[(c, gid)]:
                g = primary.get(r.player_id)
                if g in wanted:
                    opp = r.away_team_id if r.team_id == r.home_team_id else r.home_team_id
                    ok.append((r.id, r.player_id, r.team_id, r.league, g, gid, gdate.isoformat(), opp, r.position))
    ok.sort()
    picked = random.Random(seed).sample(ok, min(n, len(ok)))
    picked.sort(key=lambda x: x[6])                  # by date: league tables are cached per day
    return picked


def replay_pick(spec, p):
    """(direction, claimed %, line) for the pick live Top Picks would make with no posted line, or None."""
    from core import top_picks
    from gamelines import props
    mean, var = p["mean"], p["var"]
    sd = math.sqrt(max(var, 1e-9))
    recent = [x["value"] for x in p["recent_games"][:10]]
    avg = sum(recent) / len(recent) if recent else None
    if not avg:
        return None
    line = top_picks.stand_in_line(avg)               # the live rule (nearest half until 2 Dec 2026)
    if line < 0.5:
        return None
    if abs((mean - line) / sd) < MIN_GAP_SDS:
        return None
    direction, prob = top_picks.favoured_side(props.over_prob(spec, mean, var, line))
    prob = round(top_picks.calibrated(prob))
    if (direction == "OVER") != (mean > line):
        return None
    if not top_picks.offered_side(line, direction):
        return None
    if not (top_picks.MIN_PROBABILITY <= prob <= MAX_PROBABILITY):
        return None
    return direction, prob, line


def collect(db, group, picked, log=print, markets=None):
    from gamelines import props
    from gamelines.models import LeaguePlayerGameStat as S
    out, zero_filled = [], 0
    for i, (sid, pid, tid, league, g, gid, gdate, opp, pos) in enumerate(picked):
        stats = db.query(S.stats).filter(S.id == sid).scalar() or {}
        for mkey in (markets or PICK_MARKETS[group])[g]:
            spec = props.market(league, mkey)
            p = props.project(db, league, pid, mkey, opp, as_of=date.fromisoformat(gdate), context=False)
            if p is None or p["games"] < 5:
                continue
            pick = replay_pick(spec, p)
            if pick is None:
                continue
            direction, prob, line = pick
            filled = props.value(spec, stats) is None
            actual = props.value(spec, {**{k: 0.0 for k in spec["stats"]}, **stats})    # appeared, nothing recorded = 0
            zero_filled += filled
            hit = actual > line if direction == "OVER" else actual < line
            out.append({"cluster": [league, tid, gid], "market": mkey, "prob": prob, "hit": int(hit),
                        "direction": direction, "line": line, "zero_filled": int(filled),
                        "push": int(actual == line)})
        if i and i % 500 == 0:
            log(f"  {group}: {i}/{len(picked)} player-games, {len(out)} picks")
    return out, zero_filled


def overconfidence(rows) -> float:
    return sum(r["prob"] for r in rows) / len(rows) - 100.0 * sum(r["hit"] for r in rows) / len(rows)


def draws(rows, seed=0, boot=BOOT):
    """Overconfidence over `boot` resamples of team-games."""
    by = defaultdict(lambda: [0.0, 0, 0])
    for r in rows:
        c = by[tuple(r["cluster"])]
        c[0] += r["prob"]
        c[1] += r["hit"]
        c[2] += 1
    clusters = list(by.values())
    rng = random.Random(seed)
    out = []
    for _ in range(boot):
        sp = sh = sn = 0
        for _ in clusters:
            c = clusters[rng.randrange(len(clusters))]
            sp += c[0]
            sh += c[1]
            sn += c[2]
        out.append(sp / sn - 100.0 * sh / sn)
    return out, len(clusters)


def _ci(xs):
    s = sorted(xs)
    mean = sum(s) / len(s)
    se = (sum((x - mean) ** 2 for x in s) / (len(s) - 1)) ** 0.5
    return s[int(0.025 * (len(s) - 1))], s[int(0.975 * (len(s) - 1))], se


def evaluate(groups: dict) -> dict:
    """{group: rows} -> per-group results, with delta vs NHL for CFB and soccer."""
    res, boot = {}, {}
    for grp, rows in groups.items():
        if not rows:
            res[grp] = {"n": 0}
            continue
        d, k = draws(rows)
        boot[grp] = d
        lo, hi, se = _ci(d)
        bins = []
        for a, b in BINS:
            br = [r for r in rows if a <= r["prob"] <= b]
            if br:
                bins.append({"bin": f"{a}-{b}", "n": len(br), "claimed": sum(r["prob"] for r in br) / len(br),
                             "hit": 100.0 * sum(r["hit"] for r in br) / len(br)})
        by_market = {}
        for m in sorted({r["market"] for r in rows}):
            mr = [r for r in rows if r["market"] == m]
            by_market[m] = {"n": len(mr), "over_share": sum(r["direction"] == "OVER" for r in mr) / len(mr),
                            "claimed": sum(r["prob"] for r in mr) / len(mr),
                            "hit": 100.0 * sum(r["hit"] for r in mr) / len(mr), "overconf": overconfidence(mr)}
        graded = [r for r in rows if not r.get("push")]           # how the site grades: a push drops out
        lo_g, hi_g, _ = _ci(draws(graded)[0]) if graded else (None, None, None)
        res_graded = {"pushes": len(rows) - len(graded), "overconf_graded": overconfidence(graded) if graded else None,
                      "graded_lo95": lo_g, "graded_hi95": hi_g}
        res[grp] = {**res_graded, "n": len(rows), "clusters": k, "claimed": sum(r["prob"] for r in rows) / len(rows),
                    "hit": 100.0 * sum(r["hit"] for r in rows) / len(rows), "overconf": overconfidence(rows),
                    "lo95": lo, "hi95": hi, "zero_filled": sum(r.get("zero_filled", 0) for r in rows),
                    "bins": bins, "by_market": by_market}
    if "nhl" in boot:
        for grp in boot:
            if grp == "nhl":
                continue
            delta = [a - b for a, b in zip(boot[grp], boot["nhl"])]
            lo, hi, se = _ci(delta)
            res[grp].update({"delta": res[grp]["overconf"] - res["nhl"]["overconf"], "d_lo95": lo, "d_hi95": hi,
                             "mde": 2.8 * se})
    return res


def evaluate_extra(extra: dict, nhl_rows: list) -> list:
    """{group: rows} for the extra markets -> one result per (group, market), Δ vs NHL with a Bonferroni bound."""
    q = 1 - 0.025 / EXTRA_DECISIONS
    nhl, _ = draws(nhl_rows, boot=BOOT_EXTRA)
    nhl_over = overconfidence(nhl_rows)
    out = []
    for grp, rows in extra.items():
        for m in sorted({r["market"] for r in rows}):
            mr = [r for r in rows if r["market"] == m]
            d, k = draws(mr, boot=BOOT_EXTRA)
            delta = sorted(a - b for a, b in zip(d, nhl))
            mean = sum(delta) / len(delta)
            se = (sum((x - mean) ** 2 for x in delta) / (len(delta) - 1)) ** 0.5
            out.append({"group": grp, "market": m, "n": len(mr), "clusters": k,
                        "claimed": sum(r["prob"] for r in mr) / len(mr), "hit": 100.0 * sum(r["hit"] for r in mr) / len(mr),
                        "overconf": overconfidence(mr), "delta": overconfidence(mr) - nhl_over,
                        "bound": delta[min(len(delta) - 1, int(q * (len(delta) - 1)))], "mde": 2.8 * se,
                        "over_share": sum(r["direction"] == "OVER" for r in mr) / len(mr)})
    return out


def report_extra(results: list, nhl_rows: list) -> str:
    L = ["## Extra CFB and soccer markets in Top Picks (docs/ABSENCE-ANALYSIS-PLAN.md)", "",
         f"NHL benchmark: {len(nhl_rows):,} picks, overconfidence {overconfidence(nhl_rows):+.1f}", "",
         "| market | picks | team-games | claimed | hit rate | overconfidence | Δ vs NHL | bound (99.64%) | MDE | overs | decision |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        dec = ("ON: goes into Top Picks" if r["bound"] <= MARGIN
               else ("off: underpowered" if r["mde"] > MARGIN else "off: more overconfident than NHL"))
        L.append(f"| {r['group']} {r['market']} | {r['n']:,} | {r['clusters']:,} | {r['claimed']:.1f}% | {r['hit']:.1f}% | "
                 f"{r['overconf']:+.1f} | {r['delta']:+.1f} | {r['bound']:+.1f} | {r['mde']:.1f} | "
                 f"{r['over_share']:.0%} | {dec} |")
    return "\n".join(L) + "\n"


def decision(r) -> str:
    if not r.get("n") or "delta" not in r:
        return "no data"
    if r["d_hi95"] <= MARGIN:
        return "ON: goes into Top Picks"
    return "off: underpowered" if r["mde"] > MARGIN else "off: more overconfident than NHL"


def report(res: dict, decide: bool = True) -> str:
    L = ["## CFB and soccer in Top Picks: calibration check (docs/ABSENCE-ANALYSIS-PLAN.md)", "",
         "| group | picks | team-games | claimed | hit rate | overconfidence [95% CI] | Δ vs NHL [95% CI] | MDE | decision |",
         "|---|---|---|---|---|---|---|---|---|"]
    for grp, r in res.items():
        if not r.get("n"):
            L.append(f"| {grp} | 0 | | | | | | | no data |")
            continue
        delta = (f"{r['delta']:+.1f} [{r['d_lo95']:+.1f}, {r['d_hi95']:+.1f}]" if "delta" in r else "(benchmark)")
        mde = f"{r['mde']:.1f}" if "mde" in r else ""
        L.append(f"| {grp} | {r['n']:,} | {r['clusters']:,} | {r['claimed']:.1f}% | {r['hit']:.1f}% | "
                 f"{r['overconf']:+.1f} [{r['lo95']:+.1f}, {r['hi95']:+.1f}] | {delta} | {mde} | "
                 f"{decision(r) if decide and grp != 'nhl' else ''} |")
    L += ["", "Hit rate by claimed probability:", ""]
    for grp, r in res.items():
        for b in r.get("bins", []):
            L.append(f"- {grp} {b['bin']}%: claimed {b['claimed']:.1f}, hit {b['hit']:.1f} (n={b['n']:,})")
    L += ["", "By market:", ""]
    for grp, r in res.items():
        for m, x in (r.get("by_market") or {}).items():
            L.append(f"- {grp} {m}: claimed {x['claimed']:.1f}, hit {x['hit']:.1f}, overconfidence "
                     f"{x['overconf']:+.1f}, overs {x['over_share']:.0%} (n={x['n']:,})")
    L += ["", "Exploratory, added after the 2 Dec run (not the rule's metric): pushes dropped, as the site grades them:", ""]
    for grp, r in res.items():
        if r.get("overconf_graded") is not None:
            L.append(f"- {grp}: {r['pushes']:,} pushes; overconfidence {r['overconf_graded']:+.1f} "
                     f"[{r['graded_lo95']:+.1f}, {r['graded_hi95']:+.1f}]")
    L += ["", "Results counted as 0 (appeared, nothing recorded): "
          + ", ".join(f"{g} {r.get('zero_filled', 0):,}" for g, r in res.items())]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", choices=sorted(GROUPS))
    ap.add_argument("--out")
    ap.add_argument("--report", nargs="*")
    ap.add_argument("--part", type=int, default=0, help="run one slice of the (fixed) sample: 0..parts-1")
    ap.add_argument("--parts", type=int, default=1, help="split the sample into this many contiguous slices")
    ap.add_argument("--extra", action="store_true", help="the extra-markets check (EXTRA_MARKETS)")
    args = ap.parse_args(argv)
    if args.report:
        merged, extra = defaultdict(list), defaultdict(list)
        for path in args.report:                    # parts of one group merge
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
            (extra if d.get("extra") else merged)[d["group"]] += d["rows"]
        order = [g for g in ("cfb", "soccer", "nhl") if g in merged]
        text = report(evaluate({g: merged[g] for g in order}), decide=not extra)
        if extra:
            text = (report_extra(evaluate_extra(extra, merged["nhl"]), merged["nhl"])
                    + "\nSecondary, no decision: the live pick markets under the same line rule\n\n" + text)
        print(text)
        summary = os.getenv("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        return 0
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        markets = EXTRA_MARKETS[args.group] if args.extra else None
        picked = sample(db, args.group, markets=markets)
        size = -(-len(picked) // args.parts)
        rows, filled = collect(db, args.group, picked[args.part * size:(args.part + 1) * size], markets=markets)
    finally:
        db.close()
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"group": args.group, "extra": args.extra, "rows": rows}, fh)
    print(f"{args.group}: {len(rows)} picks ({filled} counted as 0) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
