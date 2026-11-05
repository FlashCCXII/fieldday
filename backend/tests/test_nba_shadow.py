"""NBA phase D2 shadow test: frozen per-stat weights, shadow rows in NBA snapshots, the blind report."""
import os
import random
import sys
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_nba_shadow.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

import availability.models  # noqa: E402,F401
from availability.models import PlayerAvailability  # noqa: E402
from basketball import absence as nba_absence  # noqa: E402
from basketball import shadow  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from core import clock  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from history import archive  # noqa: E402
from history.models import ProjectionSnapshot  # noqa: E402
from hub.cache import HubCache  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([Team(id=1, full_name="A", abbreviation="AAA"), Team(id=2, full_name="B", abbreviation="BBB")])
MINS = {10: 34, 11: 30, 12: 26, 13: 22, 14: 18, 15: 14}
db.add_all([Player(id=p, full_name=f"P{p}") for p in MINS])
today = clock.sports_today()
D0 = today - timedelta(days=30)
for g in range(12):
    db.add(Game(id=g + 1, game_date=D0 + timedelta(days=2 * g), home_team_id=1, away_team_id=2, home_team_score=100,
                away_team_score=95, season_type=2))
    for p, m in MINS.items():
        db.add(PlayerGameStats(player_id=p, game_id=g + 1, team_id=1, is_home=True, minutes_played=m,
                               points=int(0.5 * m), rebounds=int(0.2 * m), assists=int(0.1 * m)))
db.add(Game(id=13, game_date=today + timedelta(days=1), home_team_id=1, away_team_id=2, season_type=2))
db.add(PlayerAvailability(league="nba", player_ref="10", source="espn", source_id="x10", status="OUT", label="Out",
                          fetched_at=datetime.now(timezone.utc)))
db.add(PlayerAvailability(league="nba", player_ref="12", source="espn", source_id="x12", status="DAY_TO_DAY",
                          label="Day-To-Day", fetched_at=datetime.now(timezone.utc)))
db.commit()

# --- freezing ------------------------------------------------------------------------------
calls = []
check("nothing to fit on: nothing frozen", (shadow.frozen(db, fit=lambda _d: calls.append(1) or {}),
                                            db.get(HubCache, shadow.FROZEN_KEY)), (None, None))
fz = shadow.frozen(db, fit=lambda _d: calls.append(1) or {"alpha_same": 0.0, "alpha_other": 0.5, "seasons": [2026]})
check("frozen with the per-stat weights from phase D and the time", (fz["weights"], "fitted_at" in fz),
      ({"pts": 0.950, "reb": 0.567, "ast": 0.701}, True))
again = shadow.frozen(db, fit=lambda _d: calls.append(1) or {"alpha_same": 9.0, "alpha_other": 9.0})
check("never refitted once stored", (again["alpha_other"], len(calls)), (0.5, 2))

# --- the shadow ---------------------------------------------------------------------------------
f_raw, who, _ = nba_absence.boost(db, 11, 1, today, None, coeffs=shadow.coeffs_of(fz))
check("the live feed's Out teammate is a new absence (Day-To-Day isn't)", [w["player_id"] for w in who], ["10"])
pts = shadow.shadow(db, 11, 2, "pts", True, fz)
reb = shadow.shadow(db, 11, 2, "reb", True, fz)
check("PTS: calibrated = off x (1 + 0.95 (f - 1))",
      (round(pts["on"][0] / pts["off"][0], 3), pts["factor"]), (round(1 + 0.95 * (f_raw - 1), 3),) * 2)
check("REB uses its own weight (0.567)", round(reb["on"][0] / reb["off"][0], 3), round(1 + 0.567 * (f_raw - 1), 3))
check("the frozen set doesn't leak: the plain boost is still the identity",
      nba_absence.boost(db, 11, 1, today, None)[0], 1.0)
check("the Out player himself: not in the slice", shadow.shadow(db, 10, 2, "pts", True, fz), None)
check("3PM isn't a shadow market", shadow.shadow(db, 11, 2, "3pm", True, fz), None)
check("no frozen set: no shadow", shadow.shadow(db, 11, 2, "pts", True, None), None)

# --- snapshot rows --------------------------------------------------------------------------------
orig = archive._project
archive._project = lambda *a, **k: {"projected_stat": 15.0, "upper_bound": 20.0, "lower_bound": 10.0, "ladder": None,
                                    "analysis": {"recent_avg": 15.0}, "likelihood": {"percentage": 51.0}, "breakdown": []}
meta = dict(game_id=13, season=2026, week=1, game_date=today + timedelta(days=1),
            kickoff_at=datetime.combine(today + timedelta(days=1), datetime.min.time()) + timedelta(hours=23),
            matchup="BBB @ AAA")
player = {"id": 11, "name": "P11", "position": None, "team_abbr": "AAA", "is_home": True, "opponent_id": 2}
lf = lambda pid, m, recent: (14.5, "recent")  # noqa: E731
row = archive._snapshot_row(db, game_meta=meta, player=player, market="pts", line_for=lf, league="nba", shadow_effects=fz)
check("snapshot: users' projection untouched, the shadow rides along",
      (row.projected, "shadow_calibrated" in row.adjustments, row.adjustments["shadow_calibrated"]["w"]), (15.0, True, 0.95))
plain = archive._snapshot_row(db, game_meta=meta, player=player, market="3pm", line_for=lf, league="nba", shadow_effects=fz)
check("snapshot: other markets carry nothing", "shadow_calibrated" in (plain.adjustments or {}), False)
none = archive._snapshot_row(db, game_meta=meta, player=player, market="pts", line_for=lf, league="nba")
check("a new slice designation is a new row, not 'unchanged'", archive._same(row, none), False)
archive._project = orig

# --- the report -------------------------------------------------------------------------------------
from analysis import nba_shadow_report as rep  # noqa: E402
from analysis import nfl_shadow_report as nsr  # noqa: E402

fitted = datetime(2026, 11, 6, 12)
k = datetime(2026, 11, 8, 0, 30)


def snap(game, pid, gen, shadow_on=True, actual=20.0):
    adj = {"shadow_calibrated": {"off": [15.0, 6.0], "on": [16.0, 6.0], "phase": "new", "absent": []}} if shadow_on else {}
    return ProjectionSnapshot(league="nba", game_id=game, team_abbr="AAA", player_id=str(pid), market="pts", projected=15.0,
                              generated_at=gen, kickoff_at=k, kind="live", adjustments=adj, actual=actual, dnp=False)


rows = nsr.rows_from([snap(1, 11, datetime(2026, 11, 7, 16)), snap(1, 11, datetime(2026, 11, 7, 22), shadow_on=False),
                      snap(2, 12, datetime(2026, 11, 7, 22))], fitted, key=rep.KEY)["pts"]
check("report: the last pre-tip-off row decides the slice", [r["cluster"] for r in rows], [("AAA", 2)])

kicks = [datetime(2026, 11, 8) + timedelta(hours=i) for i in range(320)]
check("not due before 150 team-games", rep.due(kicks[:149], datetime(2027, 1, 1), 150), None)
check("due at the 150th once settled", rep.due(kicks, kicks[149] + timedelta(days=1), 150), kicks[149])
check("not settled yet: not due", rep.due(kicks, kicks[149] - timedelta(hours=1), 150), None)


def fake(n, noise, delta=0.5, seed=1):
    rng = random.Random(seed)
    out = []
    for c in range(n):
        for _ in range(4):
            a = 15 + noise * rng.gauss(0, 1)
            out.append({"cluster": ("T", c), "phase": "new", "actual": a, "off": (15.0, 6.0), "on": (15.0 + delta, 6.0),
                        "kickoff": kicks[c]})
    return {"pts": out}


quiet = fake(160, 0.5)
j = rep.judge(quiet, nsr.team_game_kickoffs(quiet["pts"]), datetime(2027, 3, 1))
check("powered at 150: judged with results", (j["stage"], "results" in j), (1, True))
check("the judgement table names the PTS decision", "PASSES" in rep.verdict(j, {}) or "fails" in rep.verdict(j, {}), True)
noisy = fake(160, 25.0, delta=4.0)
j2 = rep.judge(noisy, nsr.team_game_kickoffs(noisy["pts"]), datetime(2027, 3, 1))
check("underpowered at 150 and 300 not reached: only the MDE", (j2["stage"], "results" in j2), (1, False))
check("underpowered verdict shows no errors", "MAE" in rep.verdict(j2, {}), False)
st = rep.status(noisy, nsr.team_game_kickoffs(noisy["pts"]), datetime(2027, 3, 1), {"weights": shadow.WEIGHTS})
check("status is blind", ("MAE" in st, "improvement" in st, "160" in st), (False, False, True))

db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
