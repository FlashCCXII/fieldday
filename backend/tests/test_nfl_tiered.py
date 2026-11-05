"""Phase 2 test A: the tiered share x volume model in the engine (football/tiered.py) and its test harness."""
import json
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_tiered.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from core import absence  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football import tiered  # noqa: E402
from football.models import NFLGame, NFLInjury, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from football.projection_engine import NFLProjectionConfig, project_nfl_player_stat  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- the arithmetic ------------------------------------------------------------------------------
eff = {"share": {"WR1|WR2|new": 0.05, "WR1|WR2|ongoing": 0.02}, "vol": {"WR1|new": -1.0}}
m = tiered.multiplier(0.20, 30.0, [{"tier": "WR1", "phase": "new", "p_out": 1.0}], "WR2", eff)
check("V2/V0 = ((s+gain) x (T0+dvol)) / (s x T0)", round(m, 4), round((0.25 * 29.0) / (0.20 * 30.0), 4))
m75 = tiered.multiplier(0.20, 30.0, [{"tier": "WR1", "phase": "new", "p_out": 0.75}], "WR2", eff)
check("Doubtful counts at 0.75", round(m75, 4), round(((0.20 + 0.0375) * 29.25) / (0.20 * 30.0), 4))
check("no coefficients: no change", tiered.multiplier(0.2, 30, [{"tier": "WR1", "phase": "new", "p_out": 1}], "WR2", None), 1.0)
check("capped at 1.5", tiered.multiplier(0.05, 30, [{"tier": "WR1", "phase": "new", "p_out": 1}], "WR2",
                                         {"share": {"WR1|WR2|new": 0.5}}), 1.5)

# --- no look-ahead: a backtest season uses only the set trained before it ------------------------------
absence._file.cache_clear()
orig = absence._file
absence._file = lambda: {"nfl_tiered": {"by_season": {"2025": {"share": {}, "vol": {}}}, "latest": {"share": {"x": 1}}}}
check("backtest 2025 -> the 2025 set (trained on < 2025)", tiered.effects_for(2025, True), {"share": {}, "vol": {}})
check("backtest season without a set -> nothing (never the later 'latest')", tiered.effects_for(2022, True), None)
check("live -> latest", tiered.effects_for(None, False), {"share": {"x": 1}})
absence._file = orig

# --- engine + designations -----------------------------------------------------------------------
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
db.add(NFLInjury(player_id="WR1", season=2026, week=9, team_abbr="CIN", report_status="Out", as_of_safe=True))
db.commit()

game = db.get(NFLGame, 99)
f, absent, _ = tiered.boost(db, "WR2", "CIN", game, as_of=game.game_date)
check("pre-game designation: WR1 Out, first game of the absence", [(a["tier"], a["phase"], a["p_out"]) for a in absent],
      [("WR1", "new", 1.0)])
check("backtest without a set for this season: tracked, not applied", f, 1.0)

coef_path = "/tmp/fieldday_tiered_coeffs.json"
with open(coef_path, "w") as fh:
    json.dump({"nfl_tiered": {"by_season": {"2026": {"share": {"WR1|WR2|new": 0.05}, "vol": {"WR1|new": -1.0}}},
                              "latest": {"share": {"WR1|WR2|new": 0.05}, "vol": {"WR1|new": -1.0}}}}, fh)
absence.COEFFS_PATH = coef_path
absence.reload()

off = NFLProjectionConfig(redistribution_mode="tiered", track_teammates=True)
on = NFLProjectionConfig(redistribution_mode="tiered", w_redistribution=1.0, track_teammates=True)
b0 = project_nfl_player_stat(db, "WR2", 2, "receptions", True, as_of=game.game_date, config=off)
b1 = project_nfl_player_stat(db, "WR2", 2, "receptions", True, as_of=game.game_date, config=on)
s, T0 = 6 / 22, 22.0
want = round(((s + 0.05) * (T0 - 1.0)) / (s * T0), 3)
check("engine: WR2 receptions scale by V2/V0", (round(b1["projected"] / b0["projected"], 3), b1["redistribution_factor"]), (want, want))
check("off: same slice tracked, nothing applied", (b0["redistribution_factor"], bool(b0["teammates_out"])), (1.0, True))
rush = project_nfl_player_stat(db, "RB1", 2, "rushing_yards", True, as_of=game.game_date, config=on)
check("rushing stats untouched (carries not modelled in A)", rush["redistribution_factor"], 1.0)

# --- the harness ------------------------------------------------------------------------------------
from analysis import nfl_tiered_test as tt  # noqa: E402


class Row:
    def __init__(self, pid):
        self.player_id, self.team_abbr, self.is_home = pid, "CIN", True
        self.receptions, self.receiving_yards, self.targets = 5, 50, 8


rows = tt.collect(db, [(Row("WR2"), game, 2), (Row("TE1"), game, 2)], scored_seasons={"2026"})
check("harness: slice rows per market, cluster by team-game", (len(rows["RECEPTIONS"]), rows["RECEPTIONS"][0]["cluster"]),
      (2, ("CIN", 99)))
check("harness: seasons without earlier-trained coefficients are skipped",
      tt.collect(db, [(Row("WR2"), game, 2)], scored_seasons={"2025"}), {})
# Play game 99 (WR1 sits, as designated) and run the complete-slice mode.
game.home_score, game.away_score = 21, 17
for pid, tg in (("WR2", 8), ("TE1", 5), ("RB1", 2)):
    db.add(NFLPlayerGameStats(player_id=pid, game_id=99, team_abbr="CIN", targets=tg, receptions=tg * 0.6,
                              receiving_yards=tg * 8, rushing_attempts=15 if pid == "RB1" else 0, offense_snaps=50))
db.commit()
from core.request_cache import clear as _clear  # noqa: E402
_clear(db)
full, cov = tt.collect_all(db, ["2026"], log=lambda *_: None)
check("complete slice: the pass catchers of the designated team-game, never the absent WR1",
      (sorted({r["cluster"] for r in full["RECEPTIONS"]}), len(full["RECEPTIONS"])), ([("CIN", 99)], 3))
check("coverage: the box-score absence had a pre-game designation", cov, {"box_absences": 1, "designated": 1})
res = tt.evaluate(rows["RECEPTIONS"])
check("evaluation reports CI, calibration and a decision", all(k in res for k in ("lo95", "hi95", "cal_off", "cal_on")), True)
check("a gain whose interval reaches 0 does not pass",
      tt.decide({"n": 10, "lo95": -0.01, "cal_on": 3, "cal_off": 3}).startswith("fails"), True)
check("calibration worse by > 1 point blocks a pass",
      tt.decide({"n": 10, "lo95": 0.02, "cal_on": 5.5, "cal_off": 4.0}).startswith("fails (calibration"), True)
check("both conditions met: passes", tt.decide({"n": 10, "lo95": 0.02, "cal_on": 4.5, "cal_off": 4.0}), "PASSES - may ship")

db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
