"""Item 27b: the teammates-out model - features, caps, the fit recovering known coefficients, and the engine hook staying off."""
import os
import random
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_absence_model.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from core import absence  # noqa: E402
from analysis import absence_fit as af  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


M = absence.Mate
team = [M("g1", 32, "G"), M("g2", 24, "G"), M("g3", 12, "G"), M("f1", 34, "F"), M("f2", 26, "F"),
        M("c1", 30, "C"), M("c2", 14, "C")]

# --- features -------------------------------------------------------------------------------------
xs, xo, ab = absence.features(team[1], team)
check("no one out: no features", (xs, xo, ab), (0.0, 0.0, []))
out = [M(m.ref, m.base, m.pos, p_out=1.0 if m.ref == "g1" else 0.0) for m in team]
xs, xo, ab = absence.features(out[1], out)
check("g1 out: the next guard's same-position share of his 32 minutes", round(xs, 2), round(32 * 24 / 36, 2))
check("and his share of it spread over everyone", round(xo, 2), round(32 * 24 / 140, 2))
check("a forward gets only the spread part", absence.features(out[3], out)[0], 0.0)
sum_same = sum(absence.features(m, out)[0] for m in out if m.pos == "G" and m.ref != "g1")
check("same-position features add up to exactly what was vacated", round(sum_same, 6), 32.0)

c = absence.Coeffs(alpha_same=0.6, alpha_other=0.3, cap=1.5, ceiling=40)
f, _ = absence.factor(out[2], out, c)
check("a 12-minute backup can't be pushed past the cap", f, 1.5)
f, _ = absence.factor(out[1], out, c)
check("ceiling: never projected above 40 minutes", round(f * 24, 1) <= 40.0, True)
check("identity when nothing is fitted", absence.factor(out[1], out, absence.Coeffs())[0], 1.0)
check("doubtful counts as part of an absence", absence.features(out[1], [M(m.ref, m.base, m.pos, 0.75 if m.ref == "g1" else 0)
                                                                         for m in team])[0] > 0, True)
check("shrinkage: half at 200 observations", absence.shrink(0.6, 200), 0.3)
check("spread widens with the boost", absence.sd_factor(1.2, absence.Coeffs(gamma_sd=0.5)), 1.1)

# --- the fit recovers known coefficients from simulated seasons -----------------------------------------
TRUE_SAME, TRUE_OTHER = 0.6, 0.3
rng = random.Random(7)
positions = {m.ref: m.pos for m in team}
team_games = {}
for t in range(12):
    games = []
    for season in (2023, 2024, 2025):
        for g in range(70):
            absent = {m.ref for m in team if m.base >= 20 and rng.random() < 0.12}
            mates = [M(m.ref, m.base, m.pos, 1.0 if m.ref in absent else 0.0) for m in team]
            played = {}
            for m in mates:
                if m.p_out:
                    continue
                x_s, x_o, _ = absence.features(m, mates)
                played[m.ref] = max(0.0, m.base + TRUE_SAME * x_s + TRUE_OTHER * x_o + rng.gauss(0, 3))
            games.append((season, (season, g), played))
    team_games[f"T{t}"] = games
rows = af.build_rows(team_games, positions, af.SPORTS["nba"])
res = af.run(rows, "nba")
check("fit recovers alpha same position (raw within 0.1)", abs(res["alpha_same_raw"] - TRUE_SAME) < 0.1, True)
check("fit recovers alpha everyone (raw within 0.1)", abs(res["alpha_other_raw"] - TRUE_OTHER) < 0.1, True)
check("trained on earlier seasons, held out the last", (res["train_seasons"], res["test_season"]), ([2023, 2024], 2025))
check("held-out slice improves, and the verdict says so",
      (res["heldout"]["dmae"] < 0, res["heldout"]["p_better"] >= 0.95, res["verdict"].startswith("improves")), (True, True, True))
check("the report says it's a best-case test", "who actually played" in af.report(res), True)

# No real effect -> no claim.
null_games = {}
for t in range(12):
    games = []
    for season in (2023, 2024):
        for g in range(60):
            absent = {m.ref for m in team if m.base >= 20 and rng.random() < 0.12}
            played = {m.ref: max(0.0, m.base + rng.gauss(0, 3)) for m in team if m.ref not in absent}
            games.append((season, (season, g), played))
    null_games[f"T{t}"] = games
nres = af.run(af.build_rows(null_games, positions, af.SPORTS["nba"]), "nba")
check("with no real effect the verdict says leave it off", nres["verdict"].startswith("no reliable"), True)

# --- engine hook: off by default, applied with a weight -------------------------------------------------
import main  # noqa: E402,F401
from basketball import absence as nba_absence  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from basketball.projection_engine import ProjectionConfig, project_player_stat  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([Team(id=1, full_name="Home", abbreviation="HOM"), Team(id=2, full_name="Away", abbreviation="AWY")])
db.add_all([Player(id=10, full_name="Star Guard", position="G"), Player(id=11, full_name="Backup Guard", position="G"),
            Player(id=12, full_name="Big", position="C")])
d0 = date(2026, 10, 1)
for i in range(12):
    gd = d0 + timedelta(days=i)
    db.add(Game(id=100 + i, game_date=gd, home_team_id=1, away_team_id=2, home_team_score=100, away_team_score=90, season_type=2))
    star_plays = i != 11                                     # the star sits the last game
    if star_plays:
        db.add(PlayerGameStats(player_id=10, game_id=100 + i, team_id=1, minutes_played=34, points=25, is_home=True))
    db.add(PlayerGameStats(player_id=11, game_id=100 + i, team_id=1, minutes_played=20 if i < 11 else 30, points=10, is_home=True))
    db.add(PlayerGameStats(player_id=12, game_id=100 + i, team_id=1, minutes_played=30, points=12, is_home=True))
db.commit()

as_of = d0 + timedelta(days=11)
f, who, _ = nba_absence.boost(db, 11, 1, as_of, as_of, absence.Coeffs(alpha_same=0.6, alpha_other=0.2, cap=1.5, ceiling=40))
check("backtest: the star who didn't play is found from the box score", [w["name"] for w in who], ["Star Guard"])
check("and the backup's minutes factor is above 1", f > 1.0, True)

base = project_player_stat(db, 11, 2, "points", True, as_of=as_of)
check("live default: no lookup, no change", (base["teammates_out"], base["absence_factor"]), ([], 1.0))
tracked = project_player_stat(db, 11, 2, "points", True, as_of=as_of, config=ProjectionConfig(track_absence=True))
check("tracked but weight 0: same number, absence visible to the backtest",
      (round(tracked["projected"], 3) == round(base["projected"], 3), [w["name"] for w in tracked["teammates_out"]]),
      (True, ["Star Guard"]))
absence._file.cache_clear()
orig = absence.load
absence.load = lambda sport: absence.Coeffs(alpha_same=0.6, alpha_other=0.2, cap=1.5)
on = project_player_stat(db, 11, 2, "points", True, as_of=as_of, config=ProjectionConfig(w_absence=1.0))
absence.load = orig
check("weight 1 with fitted coefficients: projection rises, breakdown says why",
      (on["projected"] > base["projected"], any(s["key"] == "teammates" for s in on["breakdown"])), (True, True))
check("the shipped coefficients file is empty = no adjustment", absence.load("nba").active, False)
rows = af.nba_rows(db)
last = [r for r in rows if r["player"] == 11 and r["absent"]]
check("fit data from the DB: the backup's game without the star is an absence row with +minutes",
      (len(last), last[0]["x_same"] > 0 if last else None, round(last[0]["y"], 1) if last else None), (1, True, 10.0))
check("NFL rows on an empty table: none, no crash", af.nfl_rows(db), [])

# --- new absences only (the 3 Nov 2026 follow-up) ----------------------------------------------------
# Star sits games 9, 10 and 11: by game 11 his absence is old news.
db.query(PlayerGameStats).filter(PlayerGameStats.player_id == 10, PlayerGameStats.game_id.in_([109, 110])).delete()
db.commit()
from core.request_cache import clear as _clear  # noqa: E402
_clear(db)
_, who_all, _ = nba_absence.boost(db, 11, 1, as_of, as_of, absence.Coeffs(alpha_same=0.6, cap=1.5), fresh_only=False)
_, who_new, _ = nba_absence.boost(db, 11, 1, as_of, as_of, absence.Coeffs(alpha_same=0.6, cap=1.5), fresh_only=True)
check("an absence already 3 games old isn't 'new' - recent form has it", ([w["name"] for w in who_all], who_new),
      (["Star Guard"], []))
rows_all = [r for r in af.nba_rows(db) if r["game"][1] == 111 and r["player"] == 11]
rows_new = [r for r in af.nba_rows(db, fresh_only=True) if r["game"][1] == 111 and r["player"] == 11]
check("the fit's new-absences rows leave him out too", (rows_all[0]["x_same"] > 0, rows_new[0]["x_same"]), (True, 0.0))

db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
