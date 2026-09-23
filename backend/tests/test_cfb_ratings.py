"""
Opponent-adjusted ratings (gamelines/ratings.py) on synthetic seasons where
the true team strengths are known.

What must hold:
  1. Fitted ratings track the true ones (the model recovers strength from
     margins against varied opposition).
  2. Home-field advantage is recovered, and a neutral site removes it.
  3. Schedule strength counts: a team that crushes FCS schools doesn't
     outrank a team that narrowly beats good ones.
  4. Walk-forward: a fit as of a date uses only games before it.
  5. The CFB backtest loader scores games from their own past only, and
     skips the first season (no prior season to lean on).
"""
import os
import random
import statistics
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_cfbratings.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from gamelines import ratings  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


rng = random.Random(3)
FBS = list(range(1, 61))
FCS = list(range(100, 110))
TRUE = {t: rng.gauss(0, 10) for t in FBS}
TRUE.update({t: rng.gauss(-22, 5) for t in FCS})
# Schedule-strength pair: 90 crushes FCS teams; 91 narrowly beats the best.
TRUE[90], TRUE[91] = 5.0, 12.0
HFA = 2.5
best = sorted(FBS, key=lambda t: -TRUE[t])[:4]


def season_games(season):
    out = []
    start = date(season, 9, 1)
    for week in range(12):
        day = start + timedelta(days=7 * week)
        pool = FBS[:]
        rng.shuffle(pool)
        for i in range(0, len(pool) - 1, 2):
            h, a = pool[i], pool[i + 1]
            m = TRUE[h] - TRUE[a] + HFA + rng.gauss(0, 13)
            out.append(ratings.GameResult(day, season, h, a, 28 + m / 2, 28 - m / 2, False))
        if week < 3:                                   # FBS v FCS early season
            for f in FCS[:6]:
                h = rng.choice(FBS)
                m = TRUE[h] - TRUE[f] + HFA + rng.gauss(0, 13)
                out.append(ratings.GameResult(day, season, h, f, 28 + m / 2, 28 - m / 2, False))
        if week < 4:
            f = FCS[week]
            out.append(ratings.GameResult(day, season, 90, f, 52, 10, False))     # +42 v FCS
            out.append(ratings.GameResult(day, season, 91, best[week], 24, 21, False))  # +3 v elite
    return out


games = season_games(2024) + season_games(2025)
priors = ratings.priors_from_classification({**{t: "fbs" for t in FBS + [90, 91]},
                                              **{t: "fcs" for t in FCS}})
END = date(2025, 12, 31)
r = ratings.fit(games, END, 2025, priors)

print("--- recovery ---")
fitted = [r.margin[t] for t in FBS]
truth = [TRUE[t] for t in FBS]
corr = statistics.correlation(fitted, truth)
check("fitted ratings track true strength (corr > 0.85)", corr > 0.85, True)
check("home-field advantage recovered within 1.5", abs(r.hfa - HFA) < 1.5, True)
check("FCS teams rated well below FBS",
      statistics.mean(r.margin[t] for t in FCS if t in r.margin) < statistics.mean(fitted) - 10, True)

print("--- schedule strength ---")
check("narrow wins over elite teams outrank blowouts of FCS schools", r.margin[91] > r.margin[90], True)

print("--- prediction ---")
p = r.predict(1, 2)
pn = r.predict(1, 2, neutral=True)
check("neutral site removes HFA", round(p["margin"] - pn["margin"], 6), round(r.hfa, 6))
check("predicted totals are football-shaped", 35 < p["total"] < 75, True)
check("unknown team -> None", r.predict(1, 9999), None)

print("--- walk-forward ---")
cut = date(2025, 10, 1)
r_cut = ratings.fit(games, cut, 2025, priors)
used = sum(1 for g in games if g.date < cut and g.season in (2024, 2025))
check("a fit uses only games before its date", r_cut.n_games, used)
check("too few games -> no fit", ratings.fit(games[:5], END, 2025, priors), None)

# === Backtest loader through the database ==========================================
print("--- backtest loader ---")
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines.models import LeagueGame, LeagueTeam  # noqa: E402
from analysis.backtest_game_lines import load_cfb, report  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
for t in set(TRUE):
    db.add(LeagueTeam(id=t, league="cfb", ext_id=str(t), name=f"T{t}",
                      classification="fcs" if t in FCS else "fbs"))
for k, g in enumerate(games):
    true_m = TRUE[g.home] - TRUE[g.away] + HFA
    db.add(LeagueGame(league="cfb", ext_id=str(k), season=g.season, week=1, game_date=g.date,
                      home_team_id=g.home, away_team_id=g.away, home_score=int(round(g.home_pts)),
                      away_score=int(round(g.away_pts)), completed=True,
                      market_home_margin=round(true_m * 2) / 2, market_total=56.0))
db.commit()
lines = load_cfb(db, 200, seed=0)
check("loader returns scored games", len(lines) > 100, True)
check("the first season is skipped (no prior season)", all(g.date.year == 2025 for g in lines), True)
buf = []
report(lines, out=buf.append)
check("report runs on CFB", any("SPREAD" in l for l in buf), True)
db.close()

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
