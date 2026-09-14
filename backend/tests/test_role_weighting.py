"""
Player movement and role change.

The scenario these adjustments exist for: a tight end spends years as a
second-string option, moves to another team, and starts. His raw history is
dominated by 20-snap games, so an unweighted average projects him at backup
output no matter how he has played since moving.

These are MECHANICAL tests - they prove the weighting does what it claims on
constructed data. Whether it improves real accuracy was settled separately, by
backtest, and the answer differs by sport:

    python analysis/backtest.py --league nfl --role-sweep --only-moved --games 3000
    python analysis/backtest.py --league nba --role-sweep --only-moved --games 3000

NFL ships with the team discount on and usage weighting OFF (it improved MAE
but degraded calibration). NBA ships with the opposite: usage weighting on, team
discount off (it was indistinguishable from doing nothing). The fitted tables
live in each engine's config docstring. Several tests below therefore pass an
explicit config rather than the default, so they keep testing the mechanism
even where the shipped setting disables it.

Do not read a passing test here as evidence the model got better.
"""
import os
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite:////tmp/fieldday_roletest.db"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

if os.path.exists("/tmp/fieldday_roletest.db"):
    os.remove("/tmp/fieldday_roletest.db")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam
from football.projection_engine import (
    NFLProjectionConfig,
    NO_ROLE_CONFIG,
    project_nfl_player_stat,
)
from core.projection_math import (
    combine_weights,
    team_weights,
    usage_weights,
    weighted_mean,
)

engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol=1e-6):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, want))


# === 1. The weighting primitives ===========================================
print("--- weighting primitives ---")

# team_weights: False means "different team", None means "unknown".
check("current team keeps full weight", team_weights([True, True], 0.4), [1.0, 1.0])
check("previous team is discounted", team_weights([True, False], 0.4), [1.0, 0.4])
check("unknown team is NOT penalised", team_weights([None, None], 0.4), [1.0, 1.0])
check("discount 1.0 disables the effect", team_weights([False, False], 1.0), [1.0, 1.0])

# usage_weights: games at the current workload keep weight, others fade.
w = usage_weights([70, 70, 20, 20], reference=70, scale=0.6)
check("matching usage keeps full weight", [round(x, 3) for x in w[:2]], [1.0, 1.0])
check("very different usage is down-weighted", w[2] < 0.6, True)
check("never below the floor", min(w) >= 0.25, True)
check("missing usage is NOT treated as zero", usage_weights([None, None], 70, 0.6), [1.0, 1.0])
check("scale None disables the effect", usage_weights([70, 20], 70, None), [1.0, 1.0])

close("weighted_mean respects weights", weighted_mean([10, 0], [1.0, 0.0]), 10.0)
close("weighted_mean skips None values", weighted_mean([10, None], [1.0, 1.0]), 10.0)
check("combine_weights multiplies element-wise",
      combine_weights([1.0, 0.5], [1.0, 0.4]), [1.0, 0.2])


# === 2. End to end: a promoted player who changed teams =====================
print("--- promoted after a move ---")

db.add_all([
    NFLTeam(id=1, team_abbr="OLD", team_name="Old Team"),
    NFLTeam(id=2, team_abbr="NEW", team_name="New Team"),
    NFLTeam(id=3, team_abbr="OPP", team_name="Opponent"),
    NFLPlayer(id="TE1", display_name="Moved TE", position="TE", team_abbr="NEW"),
])
db.commit()

TODAY = date(2026, 12, 1)
# 10 games as a backup elsewhere: 18 snaps, 20 receiving yards.
# Then 3 games as a starter on the new team: 62 snaps, 80 receiving yards.
history = (
    [("OLD", 18, 20.0)] * 10
    + [("NEW", 62, 80.0)] * 3
)
# Oldest first when building, so the most recent games are the new-team ones.
for i, (abbr, snaps, yards) in enumerate(history):
    gid = 500 + i
    db.add(NFLGame(id=gid, game_id_str=f"g{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(len(history) - i) * 7),
                   home_team_abbr=abbr, away_team_abbr="OPP",
                   home_score=21, away_score=17))
    db.add(NFLPlayerGameStats(player_id="TE1", game_id=gid, team_abbr=abbr,
                              receiving_yards=yards, receptions=5,
                              offense_snaps=snaps))
db.commit()

off = project_nfl_player_stat(db, "TE1", 3, "receiving_yards", True,
                              config=NO_ROLE_CONFIG)
on = project_nfl_player_stat(db, "TE1", 3, "receiving_yards", True,
                             config=NFLProjectionConfig())

print(f"    without role adjustment: {off['projected']:.1f} yds")
print(f"    with role adjustment:    {on['projected']:.1f} yds")
print(f"    (backup years 20.0, starter games 80.0)")

check("movement is detected", on["team_changed"], True)
check("only the new-team games count as current", on["games_with_current_team"], 3)
check("usage shift detected as an increase", on["usage_shift"] > 1.0, True)
check("adjustment moves the projection UP toward the new role",
      on["projected"] > off["projected"], True)
# NOTE: the unadjusted number lands around 54, not near the backup's 20.
# Recency decay (half_life=4) already leans hard on the three most recent games,
# so it was ALREADY doing part of this job before any of this was added. The
# movement weighting is worth roughly another 10 yards here, not the full 60 the
# naive framing implies. Worth keeping in view when reading the sweep: the
# headroom being competed over is the gap between 54 and 80, not 20 and 80.
check("meaningful shift, not a rounding difference",
      on["projected"] - off["projected"] > 5.0, True)
check("with it, past the midpoint of the two roles", on["projected"] > 50.0, True)
# It must not overshoot into "ignore everything but the last three games".
check("still bounded by the observed range",
      20.0 <= on["projected"] <= 80.0, True)


# === 3. A player who did NOT move or change role ===========================
print("--- steady player is untouched ---")

db.add(NFLPlayer(id="WR2", display_name="Steady WR", position="WR", team_abbr="NEW"))
db.commit()
for i in range(12):
    gid = 700 + i
    db.add(NFLGame(id=gid, game_id_str=f"s{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(12 - i) * 7),
                   home_team_abbr="NEW", away_team_abbr="OPP",
                   home_score=21, away_score=17))
    db.add(NFLPlayerGameStats(player_id="WR2", game_id=gid, team_abbr="NEW",
                              receiving_yards=60.0, receptions=4, offense_snaps=55))
db.commit()

steady_off = project_nfl_player_stat(db, "WR2", 3, "receiving_yards", True,
                                     config=NO_ROLE_CONFIG)
steady_on = project_nfl_player_stat(db, "WR2", 3, "receiving_yards", True,
                                    config=NFLProjectionConfig())

check("no movement detected", steady_on["team_changed"], False)
# The adjustments must be a NO-OP for the large majority of players. If they
# move a steady player's number at all, the sweep results would be measuring
# something other than what they claim to.
close("projection is unchanged for a steady player",
      steady_on["projected"], steady_off["projected"], tol=0.05)


# === 4. Missing snap data must not distort anything ========================
print("--- missing snap counts ---")

db.add(NFLPlayer(id="RB3", display_name="No Snaps RB", position="RB", team_abbr="NEW"))
db.commit()
for i in range(10):
    gid = 900 + i
    db.add(NFLGame(id=gid, game_id_str=f"n{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(10 - i) * 7),
                   home_team_abbr="NEW", away_team_abbr="OPP",
                   home_score=21, away_score=17))
    # offense_snaps left as None - snap coverage is ~82% after the crosswalk.
    db.add(NFLPlayerGameStats(player_id="RB3", game_id=gid, team_abbr="NEW",
                              rushing_yards=55.0, rushing_attempts=12))
db.commit()

# Usage weighting is OFF in the shipped NFL config (it hurt calibration - see
# the fitted table in football/projection_engine.py), so this forces it on.
# Otherwise the test would pass trivially and prove nothing about the guard.
usage_on = NFLProjectionConfig(usage_scale=0.60)
no_snaps_off = project_nfl_player_stat(db, "RB3", 3, "rushing_yards", True,
                                       config=NO_ROLE_CONFIG)
no_snaps_on = project_nfl_player_stat(db, "RB3", 3, "rushing_yards", True,
                                      config=usage_on)
check("no usage reference when snaps are missing", no_snaps_on["usage_reference"], None)
close("projection unchanged when snaps are missing",
      no_snaps_on["projected"], no_snaps_off["projected"], tol=0.05)


print(f"\n{'='*60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
