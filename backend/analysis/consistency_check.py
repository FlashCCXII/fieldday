"""
Does the consistency rating mean anything? Decides it per market, on held-out
games, before core/consistency.py is allowed to show a badge.

    python analysis/consistency_check.py --league nfl --games 3000 \
        --stat RECEIVING_YARDS --stat RUSHING_YARDS --stat PASSING_YARDS --stat RECEPTIONS
    python analysis/consistency_check.py --league nba --games 3000 --stat pts --stat reb --stat ast

Method
------
1. Project every sample walk-forward with the LIVE config (what users see).
   cv = sd / projected for each.
2. Split the samples in half at random (fixed seed). Tier cut points are the
   cv terciles of half A; half B is scored - so the tiers are never judged on
   the data that defined them.
3. On half B, per tier: realized spread = mean |actual - projected| /
   mean projected. If the rating works, High < Medium < Low.
4. Bootstrap the Low-minus-High gap. PASS needs the order to hold AND the gap
   to be positive in >= 95% of resamples.

Also printed per tier, for information: sd(z) = sd((actual - projected)/sd).
Equal across tiers means the PROBABILITY already prices volatility correctly;
the audit found 0.91 (steady) vs 0.74 (volatile) on receiving yards, i.e.
volatile players' spread overstated. That doesn't stop the rating from ranking
correctly - step 4 is what decides that - but it is why the cv correction
(--cv-sweep in backtest.py) is worth re-running alongside this.

Only PASSING markets print a CUTOFFS line; paste those into core/consistency.py.
"""
import argparse
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analysis import backtest as bt  # noqa: E402


def collect(db, samples, stat_col, config, project, min_projection=0.25):
    rows = []
    for stat_row, game, opponent_id in samples:
        if opponent_id is None:
            opponent_id = game.away_team_id if stat_row.is_home else game.home_team_id
        r = project(db, stat_row.player_id, opponent_id, stat_col, bool(stat_row.is_home),
                    as_of=game.game_date, config=config)
        if r is None or r["recent_avg"] <= 0 or r["projected"] <= 0 or r["sd"] <= 0:
            continue
        rows.append((r["projected"], r["sd"], float(getattr(stat_row, stat_col, 0) or 0)))
    if rows and min_projection > 0:          # same floor as backtest.run
        med = sorted(p for p, _, _ in rows)[len(rows) // 2]
        rows = [x for x in rows if x[0] >= med * min_projection]
    return rows


def spread(rows):
    return statistics.mean(abs(a - p) for p, _, a in rows) / statistics.mean(p for p, _, _ in rows)


def sdz(rows):
    z = [(a - p) / s for p, s, a in rows]
    return statistics.pstdev(z) if len(z) > 1 else float("nan")


def tier_of(cv, cuts):
    return "high" if cv <= cuts[0] else "medium" if cv <= cuts[1] else "low"


def check_market(rows, seed=11, iterations=2000):
    rng = random.Random(seed)
    idx = list(range(len(rows)))
    rng.shuffle(idx)
    half = len(idx) // 2
    a = [rows[i] for i in idx[:half]]
    b = [rows[i] for i in idx[half:]]
    cvs = sorted(s / p for p, s, _ in a)
    cuts = (cvs[len(cvs) // 3], cvs[2 * len(cvs) // 3])
    tiers = {"high": [], "medium": [], "low": []}
    for r in b:
        tiers[tier_of(r[1] / r[0], cuts)].append(r)
    if min(len(v) for v in tiers.values()) < 30:
        return cuts, tiers, None, None
    ordered = spread(tiers["high"]) < spread(tiers["medium"]) < spread(tiers["low"])
    wins = 0
    for _ in range(iterations):
        hi = [rng.choice(tiers["high"]) for _ in tiers["high"]]
        lo = [rng.choice(tiers["low"]) for _ in tiers["low"]]
        wins += spread(lo) > spread(hi)
    return cuts, tiers, ordered, wins / iterations


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", choices=("nba", "nfl"), default="nfl")
    ap.add_argument("--stat", action="append", default=None)
    ap.add_argument("--games", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    league = bt.LEAGUES[args.league]
    stats = args.stat or [league["default_stat"]]
    try:
        bt.run_migrations(bt.engine)
    except Exception as exc:  # noqa: BLE001
        print(f"  (schema check failed: {exc})")
    db = bt.SessionLocal()
    try:
        if args.league == "nfl":
            raw = bt.collect_nfl_samples(db, args.games, mode="spread", seed=args.seed)
            samples = [(s, g, o) for s, g, o in raw
                       if bt.nfl_prior_count(db, s.player_id, g.game_date) >= bt.MIN_PRIOR_GAMES]
        else:
            samples = [(s, g, None) for s, g in bt.collect_samples(db, args.games)
                       if (g.away_team_id if s.is_home else g.home_team_id) is not None
                       and bt.prior_game_count(db, s.player_id, g.game_date) >= bt.MIN_PRIOR_GAMES]
        print(f"{args.league.upper()}: {len(samples)} usable samples")
        passed = {}
        for key in stats:
            match = next((k for k in league["stats"] if k.lower() == key.lower()), None)
            if match is None:
                print(f"Unknown stat {key}")
                continue
            rows = collect(db, samples, league["stats"][match], league["default"], league["project"])
            print(f"\n=== {match.upper()} === (n={len(rows)})")
            if len(rows) < 200:
                print("  too few samples to judge (need 200+)")
                continue
            cuts, tiers, ordered, p = check_market(rows)
            print(f"  cut points (cv, from half A): high <= {cuts[0]:.3f} < medium <= {cuts[1]:.3f} < low")
            print("  tier      n   realized spread   sd(z)     (half B)")
            for t in ("high", "medium", "low"):
                v = tiers[t]
                if v:
                    print(f"  {t:<7} {len(v):>4}   {spread(v):>8.3f}        {sdz(v):5.2f}")
            if p is None:
                print("  VERDICT: too few per tier")
                continue
            ok = ordered and p >= 0.95
            print(f"  order High < Medium < Low: {'yes' if ordered else 'NO'};  "
                  f"P(Low spread > High) = {p:.3f}")
            print(f"  VERDICT: {'PASS' if ok else 'FAIL - no rating for this market'}")
            if ok:
                passed[match.upper()] = (round(cuts[0], 3), round(cuts[1], 3))
        if passed:
            print("\nPaste into core/consistency.py CUTOFFS:")
            print(f'    "{args.league}": {passed!r},')
        else:
            print("\nNo market passed - leave CUTOFFS empty for this league.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
