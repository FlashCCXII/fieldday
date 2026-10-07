"""
Defence by position and role (item 3d, football/defense_vs_position.py).

Mechanical tests on a constructed league: the factor points the right way per
bucket, is schedule-adjusted, shrinks, replaces (not stacks on) the team
factor, and the UI context line ranks the raw numbers. Whether it beats the
team-level factor on real games is the backtest's call:

    python analysis/backtest.py --league nfl --dvp-sweep --games 3000
"""
import os
import sys
import types
from dataclasses import replace
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite:////tmp/fieldday_dvp.db"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from database.base import Base  # noqa: E402
from football import defense_vs_position as dvp  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from football.projection_engine import DEFAULT_CONFIG, project_nfl_player_stat, defense_context  # noqa: E402

engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def ok(name, cond, detail=None):
    (PASS if cond else FAIL).append((name, detail, True))


OFFENSES = ["O1", "O2", "O3", "O4", "O5", "O6", "ELITE"]
NEUTRAL = ["N1", "N2", "N3", "N4", "N5", "N6"]
DEFENSES = NEUTRAL + ["SOFT", "TOUGH", "FAIR"]
ids = {}
for i, abbr in enumerate(OFFENSES + DEFENSES, start=1):
    db.add(NFLTeam(id=i, team_abbr=abbr, team_name=abbr))
    ids[abbr] = i
for o in OFFENSES:
    db.add(NFLPlayer(id=f"{o}_QB", display_name=f"{o} QB", position="QB", team_abbr=o))
    db.add(NFLPlayer(id=f"{o}_WR1", display_name=f"{o} WR1", position="WR", team_abbr=o))
    db.add(NFLPlayer(id=f"{o}_WR2", display_name=f"{o} WR2", position="WR", team_abbr=o))
    db.add(NFLPlayer(id=f"{o}_RB", display_name=f"{o} RB", position="RB", team_abbr=o))
db.commit()

BASE = {"WR1": (100, 9), "WR2": (50, 5)}
gid = [0]


def game(off, dfn, d, wr1=None, wr2=None, rb=None):
    gid[0] += 1
    g = NFLGame(id=gid[0], game_id_str=f"g{gid[0]}", season=2025, week=gid[0], game_date=d,
                home_team_abbr=off, away_team_abbr=dfn, home_score=20, away_score=17)
    db.add(g)
    w1y, w1t = wr1 or ((150, 10) if off == "ELITE" else BASE["WR1"])
    w2y, w2t = wr2 or ((60, 5) if off == "ELITE" else BASE["WR2"])
    ry = rb if rb is not None else 80
    rows = [
        NFLPlayerGameStats(player_id=f"{off}_QB", game_id=g.id, team_abbr=off, offense_snaps=60,
                           pass_attempts=35, pass_completions=22, passing_yards=250),
        NFLPlayerGameStats(player_id=f"{off}_WR1", game_id=g.id, team_abbr=off, offense_snaps=60,
                           targets=w1t, receptions=w1t - 3, receiving_yards=w1y),
        NFLPlayerGameStats(player_id=f"{off}_WR2", game_id=g.id, team_abbr=off, offense_snaps=50,
                           targets=w2t, receptions=w2t - 2, receiving_yards=w2y),
        NFLPlayerGameStats(player_id=f"{off}_RB", game_id=g.id, team_abbr=off, offense_snaps=40,
                           rushing_attempts=16, rushing_yards=ry, targets=2, receptions=2, receiving_yards=10),
    ]
    db.add_all(rows)


start = date(2025, 9, 7)
for w in range(4):                                   # baselines, against neutral defences
    for i, o in enumerate(OFFENSES):
        game(o, NEUTRAL[(i + w) % len(NEUTRAL)], start + timedelta(days=7 * w))
for w in range(4, 8):
    d = start + timedelta(days=7 * w)
    o = OFFENSES[w - 4]                              # O1..O4 face SOFT: WR1s +50%, same targets
    game(o, "SOFT", d, wr1=(150, 9))
    if w < 6:
        game(["O5", "O6"][w - 4], "TOUGH", d, rb=48)  # backs held to 60%
    game("ELITE", "FAIR", d)                          # an elite WR1 getting his usual 150
    for i, o2 in enumerate(["O5", "O6"] if w >= 6 else []):
        game(o2, NEUTRAL[(i + w) % len(NEUTRAL)], d)
db.commit()

AS_OF = date(2025, 11, 1)
CFG = replace(DEFAULT_CONFIG, defense_mode="position")
t = dvp.table(db, AS_OF)

# --- buckets ------------------------------------------------------------------------
check("WR1 identified from pre-game target baseline", t.bucket_of("O1_WR1", "WR", AS_OF), "WR1")
check("the other receiver is WR2+", t.bucket_of("O1_WR2", "WR", AS_OF), "WR2")
check("a depth override decides it when set", t.bucket_of("O1_WR2", "WR", AS_OF, override_rank=1), "WR1")

# --- direction per bucket --------------------------------------------------------------
f_wr1, n_wr1, _ = dvp.factor(db, "SOFT", "WR1", "receiving_yards", AS_OF, CFG)
f_wr2, _, _ = dvp.factor(db, "SOFT", "WR2", "receiving_yards", AS_OF, CFG)
f_rb, _, _ = dvp.factor(db, "TOUGH", "RB", "rushing_yards", AS_OF, CFG)
f_rb_soft, _, _ = dvp.factor(db, "SOFT", "RB", "rushing_yards", AS_OF, CFG)
# 4 games at 1.5x, no prior season: 1 + 0.5 * 4/8 = 1.25, then w_defense 0.5 -> 1.125
ok("SOFT: WR1s projected up (1.125)", abs(f_wr1 - 1.125) < 1e-6, f_wr1)
check("current-season games counted", n_wr1, 4)
ok("SOFT: WR2s untouched", abs(f_wr2 - 1.0) < 1e-6, f_wr2)
ok("TOUGH: backs projected down", f_rb < 0.95, f_rb)
ok("SOFT: backs untouched", abs(f_rb_soft - 1.0) < 1e-6, f_rb_soft)

# --- schedule adjustment ------------------------------------------------------------------
f_fair, _, _ = dvp.factor(db, "FAIR", "WR1", "receiving_yards", AS_OF, CFG)
ok("FAIR gave up 150 a game, but only to an elite WR1 getting his usual: no adjustment",
   abs(f_fair - 1.0) < 1e-6, f_fair)

# --- volume vs efficiency ------------------------------------------------------------------------
eff_only = replace(CFG, dvp_w_volume=0.0)
f_eff, _, _ = dvp.factor(db, "SOFT", "WR1", "receiving_yards", AS_OF, eff_only)
ok("SOFT's extra yards came per target, so efficiency-only keeps the adjustment",
   abs(f_eff - 1.125) < 1e-6, f_eff)
f_tgt, _, _ = dvp.factor(db, "SOFT", "WR1", "targets", AS_OF, eff_only)
ok("volume markets get nothing with w_volume 0", abs(f_tgt - 1.0) < 1e-6, f_tgt)

# --- shrinkage ------------------------------------------------------------------------------------------
check("no data: neutral", dvp._blend(None, None, 0, 0, 4.0, 0.5), 1.0)
ok("prior season only: regressed toward 1", abs(dvp._blend(None, 2.0, 0, 4, 4.0, 0.5) - 1.25) < 1e-9)
ok("one current game barely moves off the prior",
   abs(dvp._blend(1.5, 1.0, 1, 0, 4.0, 0.5) - 1.1) < 1e-9)
ok("more games, more weight", dvp._blend(1.5, None, 6, 0, 4.0, 0.5) > dvp._blend(1.5, None, 2, 0, 4.0, 0.5))
early = date(2025, 10, 6)       # after SOFT's first game only (Oct 5)
f_early, n_early, _ = dvp.factor(db, "SOFT", "WR1", "receiving_yards", early, CFG)
check("as_of: games on or after the date are invisible", n_early, 1)
ok("one game: shrunk hard (1 + 0.5 * 1/5 * 0.5)", abs(f_early - 1.05) < 1e-6, f_early)

# --- the engine: replaces the team factor ----------------------------------------------------------------
team = project_nfl_player_stat(db, "O5_WR1", ids["SOFT"], "receiving_yards", True, as_of=AS_OF)
pos = project_nfl_player_stat(db, "O5_WR1", ids["SOFT"], "receiving_yards", True, as_of=AS_OF, config=CFG)
ok("position mode applies the bucket factor in place of the team one",
   abs(pos["defense_multiplier"] - 1.125) < 1e-3, pos["defense_multiplier"])
check("bucket reported", pos["defense_bucket"], "WR1")
check("team mode reports no bucket", team["defense_bucket"], None)
step = next(s for s in pos["breakdown"] if s["key"] == "defense")
ok("breakdown says who it's measured against", "WR1" in step["label"], step["label"])
check("only one defence step (replaced, not stacked)",
      sum(1 for s in pos["breakdown"] if s["key"] == "defense"), 1)

# --- per-stat modes (defense_mode_by_stat) ------------------------------------------------------------
from football.projection_engine import DVP_MIXED  # noqa: E402
mixed = replace(DEFAULT_CONFIG, defense_mode_by_stat=DVP_MIXED)
rec = project_nfl_player_stat(db, "O5_WR1", ids["SOFT"], "receiving_yards", True, as_of=AS_OF, config=mixed)
rush = project_nfl_player_stat(db, "O1_RB", ids["TOUGH"], "rushing_yards", True, as_of=AS_OF, config=mixed)
check("mixed: receiving goes position-level", rec["defense_bucket"], "WR1")
check("mixed: rushing gets no defence factor", (rush["defense_multiplier"], rush["defense_samples"]), (1.0, 0))

# --- the context line ------------------------------------------------------------------------------------
ctx = defense_context(db, "O5_WR1", ids["SOFT"], "RECEIVING_YARDS", AS_OF)
ok("SOFT allows the 2nd-most receiving yards to WRs", ctx and ctx["rank"] == 2 and ctx["text"].startswith(
    "Allows the 2nd-most receiving yards to WRs (last 4 games"), ctx)
fair = defense_context(db, "O5_WR1", ids["FAIR"], "RECEIVING_YARDS", AS_OF)
ok("FAIR tops the raw table (it faced ELITE) but its adjusted note stays silent",
   fair and fair["rank"] == 1 and fair["adjusted_note"] is None, fair)
ok("with the schedule-adjusted note", ctx and "+12%" in (ctx["adjusted_note"] or ""), ctx)
ctx_rb = defense_context(db, "O1_RB", ids["TOUGH"], "RUSHING_YARDS", AS_OF)
ok("TOUGH allows the fewest rushing yards to RBs", ctx_rb and "fewest rushing yards to RBs" in ctx_rb["text"], ctx_rb)
check("no context for a market without a defensive split", defense_context(db, "O1_RB", ids["TOUGH"], "FUMBLES_LOST", AS_OF), None)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
