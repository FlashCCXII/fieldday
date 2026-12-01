"""Pull toward the line (analysis/line_pull_test.py): the harness, on synthetic weeks with known answers."""
import os
import random
import sys
from datetime import date, datetime, timedelta

DB = "/tmp/fieldday_linepull.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from analysis import line_pull_test as lp  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


check("gap buckets", [lp.bucket(p, 100) for p in (95, 85, 70, 50)], [0, 1, 2, 3])
check("small lines use max(line, 1)", lp.bucket(1.0, 0.5), 3)
check("weeks start Monday", lp.week_of(datetime(2026, 11, 29, 20)), date(2026, 11, 23))


def synth(weeks=6, n=400, truth="line", seed=1):
    """truth='line': the line is right and our projection is noisy; 'model': the reverse."""
    rng = random.Random(seed)
    rows = []
    for wk in range(weeks):
        for i in range(n):
            mu = rng.uniform(10, 60)
            line, proj = (mu + rng.gauss(0, 1), mu + rng.gauss(0, 12)) if truth == "line" else \
                (mu + rng.gauss(0, 12), mu + rng.gauss(0, 1))
            actual = max(0.0, rng.gauss(mu, 8))
            rows.append({"league": "nfl", "market": "RECEIVING_YARDS", "cluster": ("nfl", f"T{i % 30}", wk * 100 + i // 2),
                         "week": date(2026, 9, 7) + timedelta(days=7 * wk), "proj": proj, "line": line,
                         "sd": 10.0, "actual": actual})
    return rows


res = lp.run(synth(truth="line"))["nfl"]
check("line right, model noisy: w near 0", res["final_w"]["V1"] < 0.15, True)
check("... and pulling helps: V1 passes", (lp.passes(res["V1"]), res["decision"].startswith("V1 passes")), (True, True))
res2 = lp.run(synth(truth="model"))["nfl"]
check("model right, line noisy: w near 1", res2["final_w"]["V1"] > 0.9, True)
check("... and nothing passes (pulling can't help)", res2["decision"].startswith("neither passes"), True)

scored = lp.walk_forward(synth(weeks=4, n=50), "V1")
check("walk-forward: weeks 1-2 only train, weeks 3-4 scored", sorted({r["week"] for r in scored}),
      [date(2026, 9, 21), date(2026, 9, 28)])
first = [r for r in scored if r["week"] == date(2026, 9, 21)]
check("a scored week's w comes from earlier weeks only",
      round(first[0]["ws"][None], 6), round(lp.fit_w([r for r in synth(weeks=4, n=50) if r["week"] < date(2026, 9, 21)]), 6))
v2 = lp.fit(synth(weeks=3, n=100), "V2")
check("V2: one w per gap bucket", sorted(v2), [0, 1, 2, 3])
check("w is clipped to [0, 1]", lp.fit_w([{"proj": 10, "line": 5, "actual": 50}]), 1.0)

# --- load: last pre-kickoff posted-line snapshot, settled, no DNP -------------------------------
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from history.models import ProjectionSnapshot as P  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
k = datetime(2026, 11, 8, 18)
base = dict(league="nfl", game_id=1, team_abbr="KC", player_id="p", market="RECEIVING_YARDS", kickoff_at=k, kind="live",
            sd=10.0, actual=55.0, dnp=False)
db.add_all([P(**base, projected=40, line=50, line_source="posted:pp", generated_at=k - timedelta(days=2)),
            P(**base, projected=45, line=52, line_source="posted:pp", generated_at=k - timedelta(hours=3)),
            P(**base, projected=99, line=52, line_source="posted:pp", generated_at=k + timedelta(hours=1)),
            P(**{**base, "player_id": "q"}, projected=30, line=31.5, line_source="recent", generated_at=k - timedelta(hours=3)),
            P(**{**base, "player_id": "r", "dnp": True, "actual": None}, projected=30, line=31.5, line_source="posted:pp",
              generated_at=k - timedelta(hours=3))])
db.commit()
rows = lp.load(db)
check("load: last pre-kickoff posted row only; no recent-form lines, no DNPs",
      [(r["proj"], r["line"]) for r in rows], [(45.0, 52.0)])
db.close()
text = lp.report(lp.run(synth()))
check("report has the decision and the fitted w's", all(k in text for k in ("decision", "w (V1", "By gap bucket")), True)

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
