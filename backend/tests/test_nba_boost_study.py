"""NBA phase D: does the teammates-out boost's extra show up? (analysis/nba_boost_study.py)"""
import json
import os
import random
import sys
from datetime import date, timedelta

DB = "/tmp/fieldday_boost.db"
CACHE = "/tmp/fieldday_boost_cache.jsonl"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (DB, CACHE):
    if os.path.exists(p):
        os.remove(p)

from analysis import nba_boost_study as bs  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- estimators on synthetic rows ------------------------------------------------------------

def synth(beta, n_abs=600, n_ctl=300, noise=1.0, ctl_bias=0.0, ctl_min_bias=0.0, seed=1):
    rng = random.Random(seed)
    out = []
    for c in range(n_abs):
        for j in range(4):
            f = 1.0 + rng.uniform(0.0, 0.3)
            p0 = 8.0 + 3 * j
            y = p0 + beta * p0 * (f - 1) + rng.gauss(0, noise)
            mproj = 20.0 + 4 * j
            out.append({"set": "absence", "cluster": ["A", c], "f": f, "base": mproj, "mproj": mproj,
                        "ma": mproj + beta * mproj * (f - 1) + rng.gauss(0, noise),
                        "p0": {"pts": p0, "reb": p0 / 3, "ast": p0 / 4},
                        "y": {"pts": y, "reb": p0 / 3, "ast": p0 / 4}})
    for c in range(n_ctl):
        for j in range(4):
            p0, mproj = 8.0 + 3 * j, 20.0 + 4 * j
            out.append({"set": "control", "cluster": ["C", c], "f": 1.0, "base": mproj, "mproj": mproj,
                        "ma": mproj + ctl_min_bias + rng.gauss(0, noise),
                        "p0": {"pts": p0, "reb": p0 / 3, "ast": p0 / 4},
                        "y": {"pts": p0 + ctl_bias + rng.gauss(0, noise), "reb": p0 / 3, "ast": p0 / 4}})
    return out


half = bs.evaluate(synth(0.5), boot=300)
b = half["beta"]["pts"]
check("beta recovers half the boost showing up", (round(b["est"], 1), b["lo"] < 0.5 < b["hi"]), (0.5, True))
check("beta_min measured on minutes the same way", round(half["beta_min"]["est"], 1), 0.5)
check("reading: calibrated, w = beta, to the shadow test", bs.decide(half).startswith("calibrated") and "0.5" in bs.decide(half),
      True)
none = bs.evaluate(synth(0.0), boot=300)
check("nothing shows up, powered: already reflected, closed", bs.decide(none).startswith("already reflected"), True)
check("... without a full-roster lead when full-roster games aren't over-projected", "full roster" in bs.decide(none), False)
lead = bs.evaluate(synth(0.0, ctl_bias=-1.0, ctl_min_bias=-2.0), boot=300)
check("full-roster games over-projected on PTS and minutes: the lead is named", "full roster" in bs.decide(lead), True)
d = lead["bias"]["pts"]["diff"]
check("difference = absence minus full roster", (round(d["est"]), d["lo"] > 0), (1, True))
wrong = bs.evaluate(synth(-1.0, noise=0.3), boot=300)
check("the extra goes the other way: closed", bs.decide(wrong).startswith("the boost points the wrong way"), True)
tiny = bs.evaluate(synth(0.5, n_abs=5, n_ctl=5, noise=6.0), boot=300)
check("tiny and noisy: underpowered, not 'no effect'", bs.decide(tiny).startswith("underpowered"), True)
text = bs.report(half, "test")
check("report has the four measures and the reading",
      all(k in text for k in ("beta PTS (primary)", "beta_min", "full roster", "Reference check", "Reading")), True)

# --- population, walk-forward coefficients, the compute loop ---------------------------------
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from basketball.models import Game, PlayerGameStats, Player, Team  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([Team(id=1, full_name="A", abbreviation="AAA"), Team(id=2, full_name="B", abbreviation="BBB")])
MINS = {10: 34, 11: 30, 12: 26, 13: 22, 14: 18, 15: 14}
db.add_all([Player(id=p, full_name=f"P{p}") for p in MINS])
D0 = date(2025, 11, 1)
for g in range(14):
    db.add(Game(id=g + 1, game_date=D0 + timedelta(days=2 * g), home_team_id=1, away_team_id=2, home_team_score=100,
                away_team_score=95, season_type=2))
    for p, m in MINS.items():
        if p == 10 and g == 12:
            continue                                   # newly out in game 13 (id 13)
        extra = 4 if (g == 12 and p != 10) else 0
        db.add(PlayerGameStats(player_id=p, game_id=g + 1, team_id=1, is_home=True, minutes_played=m + extra,
                               points=int(0.5 * (m + extra)), rebounds=5, assists=3))
db.commit()

rows, clusters = bs.population(db)
sets = {r["game"]: r["set"] for r in rows}
check("population = phase C's: the new absence and the full-roster games", (sets.get(13), sets.get(14)), ("absence", "control"))
check("random half: deterministic, a subset", (bs.half_of(clusters) == bs.half_of(list(clusters)),
                                                bs.half_of(clusters) <= set(clusters)), (True, True))
check("walk-forward: a season with no earlier seasons gets no coefficients", bs.season_coeffs(db, [2025], path=None), {})

fake = lambda db, pid, opp, col, home, as_of=None, config=None: {"projected": 10.0, "projected_minutes": 30.0}  # noqa: E731
n, _, left = bs.compute(db, rows, {}, cache=CACHE, project=fake, log=lambda *_: None)
check("no coefficients: every row skipped (never a look-ahead fit)",
      (n, left, len(bs.load_cache(CACHE))), (len(rows), 0, 0))
os.remove(CACHE)
coeffs = {2025: {"alpha_same": 0.0, "alpha_other": 0.5}}
n, _, left = bs.compute(db, rows, coeffs, cache=CACHE, project=fake, log=lambda *_: None)
got = {r["key"]: r for r in bs.load_cache(CACHE)}
k13 = got.get("13:11") or {}
check("absence game: a teammate gets f > 1, base = his plain window mean",
      (k13.get("f", 1) > 1, round(k13.get("base") or 0, 1), k13.get("set")), (True, 30.0, "absence"))
check("full-roster game: f = 1", got.get("14:11", {}).get("f"), 1.0)
check("actuals and the off projection are stored", (k13.get("ma"), k13.get("p0", {}).get("pts")), (34.0, 10.0))
n2, _, left2 = bs.compute(db, rows, coeffs, cache=CACHE, project=fake, log=lambda *_: None)
check("resumable: a second call redoes nothing", (n2, left2), (0, 0))

# The real engine runs on the same rows (integration).
real = bs.one(db, next(r for r in rows if r["game"] == 13 and r["player"] == 11), coeffs,
              {g.id: (g.home_team_id, g.away_team_id) for g in db.query(Game)})
check("real engine: off projections and minutes for all three stats",
      (sorted(real["p0"]) if real else None, (real or {}).get("mproj", 0) > 0), (["ast", "pts", "reb"], True))
db.close()

print(f"\n{'=' * 60}")
for n_, g_, w_ in FAIL:
    print(f"FAIL {n_}: got {g_!r}, want {w_!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
for p in (DB, CACHE):
    if os.path.exists(p):
        os.remove(p)
sys.exit(1 if FAIL else 0)
