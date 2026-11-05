"""Prospective shadow test (docs/ABSENCE-ANALYSIS-PLAN.md): frozen coefficients, shadow rows in snapshots, the report."""
import json
import os
import sys
import types
from datetime import date, datetime, timedelta

DB = "/tmp/fieldday_shadow.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import availability.models  # noqa: E402,F401 - the live feed's table
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football import tiered  # noqa: E402
from football.models import NFLGame, NFLInjury, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from history import archive  # noqa: E402
from history.models import ProjectionSnapshot  # noqa: E402
from hub.cache import HubCache  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
T = date(2026, 10, 10)
db.add_all([NFLTeam(id=1, team_abbr="CIN", team_name="Bengals"), NFLTeam(id=2, team_abbr="PIT", team_name="Steelers")])
for pid, pos in (("WR1", "WR"), ("WR2", "WR"), ("TE1", "TE"), ("RB1", "RB")):
    db.add(NFLPlayer(id=pid, display_name=pid, position=pos, team_abbr="CIN"))
for i in range(8):
    gid = i + 1
    db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=2026, week=i + 1, game_date=T - timedelta(days=7 * (8 - i)),
                   home_team_abbr="CIN", away_team_abbr="PIT", home_score=24, away_score=20))
    for pid, tg, ca in (("WR1", 10, 0), ("WR2", 6, 0), ("TE1", 4, 0), ("RB1", 2, 15)):
        db.add(NFLPlayerGameStats(player_id=pid, game_id=gid, team_abbr="CIN", targets=tg, receptions=tg * 0.6,
                                  receiving_yards=tg * 8, rushing_attempts=ca, rushing_yards=ca * 4, offense_snaps=50))
db.add(NFLGame(id=99, game_id_str="next", season=2026, week=9, game_date=T + timedelta(days=3),
               home_team_abbr="CIN", away_team_abbr="PIT"))
# Live report: no as_of_safe needed (live reads the current report).
db.add(NFLInjury(player_id="WR1", season=2026, week=9, team_abbr="CIN", report_status="Out", as_of_safe=False))
db.commit()

EFF = {"share": {"WR1|WR2|new": 0.05}, "vol": {"WR1|new": -1.0}}

# --- freezing ----------------------------------------------------------------------------------
calls = []
check("nothing to fit on: nothing frozen, nothing stored",
      (tiered.frozen_effects(db, fit=lambda _db: calls.append(1) or {}), db.get(HubCache, tiered.FROZEN_KEY)), (None, None))
frozen = tiered.frozen_effects(db, fit=lambda _db: calls.append(1) or {**EFF, "seasons": [2023, 2024, 2025, 2026]})
check("first use fits and stores, with the time it was frozen", (frozen["share"], "fitted_at" in frozen), (EFF["share"], True))
again = tiered.frozen_effects(db, fit=lambda _db: calls.append(1) or {"share": {"x": 9}, "vol": {}})
check("frozen: never refitted once stored", (again, len(calls)), (frozen, 2))

# --- the shadow ---------------------------------------------------------------------------------
sh = tiered.shadow(db, "WR2", "CIN", 99, "RECEPTIONS", 2, True, frozen)
s, T0 = 6 / 22, 22.0
want = round(((s + 0.05) * (T0 - 1.0)) / (s * T0), 3)
check("in the slice: off and tiered from the same engine call, tiered = off x V2/V0",
      (round(sh["on"][0] / sh["off"][0], 3), sh["factor"], sh["phase"], [a["tier"] for a in sh["absent"]]),
      (want, want, "new", ["WR1"]))
check("the frozen set doesn't leak outside the shadow", tiered.effects_for(None, False), None)
check("rushing markets: no shadow", tiered.shadow(db, "RB1", "CIN", 99, "RUSHING_YARDS", 2, True, frozen), None)
check("the absent player himself: not in the slice", tiered.shadow(db, "WR1", "CIN", 99, "RECEPTIONS", 2, True, frozen), None)
check("no frozen set: no shadow", tiered.shadow(db, "WR2", "CIN", 99, "RECEPTIONS", 2, True, None), None)

# --- snapshot rows: users see the off projection; the shadow rides along ----------------------
orig = archive._project
archive._project = lambda *a, **k: {"projected_stat": 3.6, "upper_bound": 5.0, "lower_bound": 2.2, "ladder": None,
                                    "analysis": {"recent_avg": 3.6}, "likelihood": {"percentage": 52.0}, "breakdown": []}
meta = dict(game_id=99, season=2026, week=9, game_date=T + timedelta(days=3),
            kickoff_at=datetime(2026, 10, 13, 17, 0), matchup="PIT @ CIN")
player = {"id": "WR2", "name": "WR2", "position": "WR", "team_abbr": "CIN", "is_home": True, "opponent_id": 2}
line_for = lambda pid, m, recent: (3.5, "recent")  # noqa: E731
row = archive._snapshot_row(db, game_meta=meta, player=player, market="RECEPTIONS", line_for=line_for,
                            now=datetime(2026, 10, 13, 15, 0), shadow_effects=frozen)
check("snapshot: the shown projection is untouched", row.projected, 3.6)
check("snapshot: the shadow is stored with it", sorted(row.adjustments["shadow_tiered"]), sorted(sh))
plain = archive._snapshot_row(db, game_meta=meta, player=player, market="RECEPTIONS", line_for=line_for,
                              now=datetime(2026, 10, 13, 15, 0))
check("no frozen set passed: no shadow key", "shadow_tiered" in (plain.adjustments or {}), False)
bt = archive._snapshot_row(db, game_meta=meta, player=player, market="RECEPTIONS", line_for=line_for,
                           as_of=T + timedelta(days=3), now=datetime(2026, 10, 13, 15, 0), shadow_effects=frozen)
check("reconstructed (as_of) rows never get a shadow", "shadow_tiered" in (bt.adjustments or {}), False)
check("a changed slice status is a new row, not 'unchanged'", archive._same(row, plain), False)
archive._project = orig

# --- the report ---------------------------------------------------------------------------------
from analysis import nfl_shadow_report as rep  # noqa: E402

fitted = datetime(2026, 11, 5, 12, 0)


def snap(game, team, pid, gen, kick, actual=4.0, shadow=True, market="RECEPTIONS", off=3.6, on=4.0):
    adj = {"shadow_tiered": {"off": [off, 1.5], "on": [on, 1.5], "phase": "new", "absent": []}} if shadow else {}
    return ProjectionSnapshot(league="nfl", game_id=game, team_abbr=team, player_id=pid, market=market, projected=off,
                              generated_at=gen, kickoff_at=kick, kind="live", adjustments=adj, actual=actual, dnp=False)


k1 = datetime(2026, 11, 8, 18, 0)
snaps = [
    snap(10, "CIN", "WR2", datetime(2026, 11, 6), k1, shadow=False),       # earlier, before the designation
    snap(10, "CIN", "WR2", datetime(2026, 11, 8, 16), k1),                 # last pre-kickoff: counts
    snap(10, "CIN", "WR2", datetime(2026, 11, 8, 19), k1, shadow=False),   # after kickoff: ignored
    snap(11, "CIN", "TE1", datetime(2026, 11, 8, 16), k1, shadow=True),
    snap(11, "CIN", "TE1", datetime(2026, 11, 8, 17), k1, shadow=False),   # WR1 upgraded: last row out of slice
    snap(12, "PIT", "WR9", datetime(2026, 11, 1), datetime(2026, 11, 2, 18)),  # kicked off before the freeze
    snap(13, "PIT", "WR8", datetime(2026, 11, 8, 16), k1, actual=None),    # not settled / DNP
]
rows = rep.rows_from(snaps, fitted)["RECEPTIONS"]
check("report: last pre-kickoff row, in-slice, prospective, settled", [(r["cluster"], r["off"], r["on"]) for r in rows],
      [(("CIN", 10), (3.6, 1.5), (4.0, 1.5))])

kicks = [datetime(2026, 11, 8) + timedelta(hours=i) for i in range(130)]
end = datetime(2027, 1, 11)
check("not due before the regular season ends, even past 120", rep.due(kicks, end, datetime(2026, 12, 1), 120), None)
check("due at the season's end when 120 came earlier", rep.due(kicks, end, datetime(2027, 1, 14), 120), end)
late = [datetime(2027, 1, 12) + timedelta(hours=i) for i in range(130)]
check("due at the 120th team-game when that comes later",
      rep.due(late, end, datetime(2027, 2, 1), 120), late[119])
check("never due before 120 team-games", rep.due(kicks[:50], end, datetime(2027, 3, 1), 120), None)


def fake(n_clusters, noise):
    out = []
    for c in range(n_clusters):
        for j in range(3):
            a = 4.0 + noise * (2.0 if c % 2 else -2.0)
            out.append({"cluster": ("T", c), "phase": "new", "actual": a, "off": (3.5, 1.5), "on": (3.9, 1.5),
                        "kickoff": kicks[min(c, 129)]})
    return {"RECEPTIONS": out}


quiet = fake(130, 0.0)
j = rep.judge(quiet, rep.team_game_kickoffs(quiet["RECEPTIONS"]), end, datetime(2027, 1, 14))
check("powered stage 1: judged, with results", (j["stage"], "results" in j), (1, True))
noisy = fake(130, 1.0)
j2 = rep.judge(noisy, rep.team_game_kickoffs(noisy["RECEPTIONS"]), end, datetime(2027, 1, 14))
check("underpowered stage 1: only the MDE, stage 2 not due", (j2["stage"], "results" in j2, j2["underpowered"] > 0.04),
      (1, False, True))
check("underpowered verdict reveals no errors", "MAE" in rep.verdict(j2, {"fitted_at": "x"}), False)
st = rep.status(noisy, rep.team_game_kickoffs(noisy["RECEPTIONS"]), end, datetime(2026, 12, 1), {"fitted_at": "x"})
check("status is blind: no MAE, no improvement", ("MAE" in st, "improvement" in st, "130" in st), (False, False, True))

db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
