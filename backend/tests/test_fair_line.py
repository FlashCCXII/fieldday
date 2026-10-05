"""
Fair line and probability ladder.

The overlay used to headline the MEAN and pre-fill the line with it. On a
right-skewed stat the median is below the mean, so the app said "projects 62"
and "63% under 62" on the same screen. The fair line - the half-point line
closest to 50/50 - replaces it as the headline.

The ladder is P(over) at every half-point, so the client's stepper is a
lookup. What must hold:

  1. Every rung equals what the single-line endpoint returns for that line.
     If they ever disagree, the stepper and the "track this bet" price do too.
  2. P(over) never rises as the line rises.
  3. The fair line really is the rung closest to 50%.
  4. For a skewed stat the fair line sits BELOW the mean - the whole point.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_fairline.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from core.projection_math import over_probability, probability_ladder  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# === 1. The maths ==============================================================
print("--- ladder maths ---")
lad = probability_ladder(62.0, 38.0, skewed=True)
n = len(lad["over_pct"])
lines = [lad["start"] + i * lad["step"] for i in range(n)]
ps = [over_probability(62.0, 38.0, l, skewed=True) for l in lines]

check("all lines are half-points", all((l * 2) % 2 == 1 for l in lines), True)
check("never rises with the line", all(a >= b for a, b in zip(ps, ps[1:])), True)
check("spans from likely-over to likely-under", ps[0] > 0.9 and ps[-1] < 0.1, True)
closest = min(ps, key=lambda p: abs(p - 0.5))
check("fair line is the rung nearest 50%",
      ps[lines.index(lad["fair_line"])], closest)
check("skewed stat: fair line below the mean", lad["fair_line"] < 62.0, True)
check("never rises with the line (displayed)",
      all(a >= b for a, b in zip(lad["over_pct"], lad["over_pct"][1:])), True)
check("over and under are complements (within rounding)",
      all(abs(o + u - 100) <= 1 for o, u in zip(lad["over_pct"], lad["under_pct"])), True)

sym = probability_ladder(62.0, 10.0, skewed=False)
check("symmetric: fair line within a point of the mean",
      abs(sym["fair_line"] - 62.0) <= 1.0, True)
check("nothing to price -> None", probability_ladder(0.0, 5.0), None)
check("no mean -> None", probability_ladder(None, 5.0), None)

big = probability_ladder(260.0, 75.0, skewed=True)
check("passing-yards scale stays bounded", len(big["over_pct"]) <= 241, True)
small = probability_ladder(0.6, 0.7, skewed=True)
check("tiny counts never go below 0.5", small["start"] >= 0.5, True)


# === 2. Through the API =========================================================
print("--- through the API ---")
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import engine, SessionLocal  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = date.today()
db.add_all([
    NFLTeam(id=12, team_abbr="HOU", team_name="Texans"),
    NFLTeam(id=17, team_abbr="KC", team_name="Chiefs"),
    NFLPlayer(id="WR1", display_name="Test WR", position="WR", team_abbr="KC"),
])
yards = [12, 95, 40, 130, 22, 61, 8, 77, 45, 150, 33, 58]   # skewed on purpose
for i, y in enumerate(yards):
    gid = 1000 + i
    db.add(NFLGame(id=gid, game_id_str=f"g{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(12 - i) * 7),
                   home_team_abbr="KC" if i % 2 else "HOU",
                   away_team_abbr="HOU" if i % 2 else "KC",
                   home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="WR1", game_id=gid, team_abbr="KC",
                              receiving_yards=float(y), receptions=4, targets=7,
                              offense_snaps=55))
db.commit()

client = TestClient(main.app)
base = "/nfl/projections/player?player_id=WR1&opponent_team_id=12&is_home=true&prop_type=RECEIVING_YARDS"
r = client.post(base)
check("200", r.status_code, 200)
body = r.json()
check("fair line returned", isinstance(body.get("fair_line"), float), True)
check("ladder returned", bool((body.get("ladder") or {}).get("over_pct")), True)
if body.get("ladder"):
    L = body["ladder"]
    check("fair line is below the headline mean on a skewed player",
          body["fair_line"] < body["projected_stat"], True)
    # Rung vs a direct request for the same line - the stepper and the tracked
    # bet price must never disagree.
    for idx in (0, len(L["over_pct"]) // 2, len(L["over_pct"]) - 1):
        line = L["start"] + idx * L["step"]
        for direction in ("OVER", "UNDER"):
            single = client.post(f"{base}&line={line}&direction={direction}").json()
            want = (L["over_pct"] if direction == "OVER" else L["under_pct"])[idx]
            check(f"rung {line} {direction} == single-line price",
                  single["likelihood"]["percentage"], want)

td = client.post("/nfl/projections/player?player_id=WR1&opponent_team_id=12"
                 "&is_home=true&prop_type=ANYTIME_TD").json()
# Anytime TD is a count market now (Oct 2026): a Poisson ladder at whole-TD lines.
check("touchdowns: Poisson ladder at 0.5/1.5/2.5/3.5",
      (td["ladder"]["start"], td["ladder"]["step"], len(td["ladder"]["over_pct"])), (0.5, 1.0, 4))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
