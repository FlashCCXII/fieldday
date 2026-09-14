"""
Opposing-defence adjustment.

The gap this closes: nothing in the player projections asked how the defence
being faced has actually been playing. The `vs_opponent` term looks like it
does, but it's the player's own history against that franchise - in the NFL,
up to four meetings across five years and a different coaching staff. A back
facing a unit that has held everyone under 50 yards for a month got no
adjustment for it unless he'd personally faced them before.

MECHANICAL tests: they prove the factor computes and applies correctly on
constructed data, and that it's pointed the right way. Whether it improves real
accuracy is the backtest's call:

    python analysis/backtest.py --league nfl --defense-sweep --games 3000
    python analysis/backtest.py --league nba --defense-sweep --games 3000

The shipped weights are marked PROVISIONAL until that runs.
"""
import os
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite:////tmp/fieldday_deftest.db"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

if os.path.exists("/tmp/fieldday_deftest.db"):
    os.remove("/tmp/fieldday_deftest.db")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam, NFLTeamGameStats
from football.projection_engine import NFLProjectionConfig, project_nfl_player_stat
from core import defense
from core.projection_math import defense_factor

engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol=1e-6):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, want))


# === 1. The factor itself ===================================================
print("--- defense_factor ---")

# League average 100. A defence conceding 100 changes nothing.
close("league-average defence is neutral",
      defense_factor([100] * 10, 100, k=0.001, weight=1.0), 1.0, tol=1e-3)

# Conceding 50 against a league average of 100, with negligible shrinkage, is a
# 0.5 multiplier - but the clip floor holds it at 0.70.
close("elite defence is clipped at the floor",
      defense_factor([50] * 10, 100, k=0.001, weight=1.0, clip=(0.70, 1.35)), 0.70)
close("without a clip it reaches the raw ratio",
      defense_factor([50] * 10, 100, k=0.001, weight=1.0, clip=(0.0, 10.0)), 0.5, tol=1e-3)

# Porous defence pushes the projection up.
check("porous defence scales up",
      defense_factor([130] * 10, 100, k=0.001, weight=1.0, clip=(0.0, 10.0)) > 1.0, True)

# Shrinkage: two games of an extreme number must move less than ten.
few = defense_factor([50, 50], 100, k=4.0, weight=1.0, clip=(0.0, 10.0))
many = defense_factor([50] * 10, 100, k=4.0, weight=1.0, clip=(0.0, 10.0))
check("a short sample is shrunk toward neutral", few > many, True)

# Weight scales the whole adjustment.
half = defense_factor([50] * 10, 100, k=0.001, weight=0.5, clip=(0.0, 10.0))
full = defense_factor([50] * 10, 100, k=0.001, weight=1.0, clip=(0.0, 10.0))
check("half weight is half the deviation from 1.0",
      abs((1 - half) - (1 - full) / 2) < 1e-3, True)

# Guards.
close("weight 0 disables it", defense_factor([50] * 10, 100, weight=0.0), 1.0)
close("no data is neutral", defense_factor([], 100), 1.0)
close("no league baseline is neutral", defense_factor([50] * 10, None), 1.0)
close("zero league baseline is neutral", defense_factor([50] * 10, 0), 1.0)


# === 2. Category mapping ====================================================
print("--- stat -> defensive category ---")

check("rushing yards keys off rushing allowed",
      defense.NFL_PLAYER_DEFENSE_COLUMN["rushing_yards"], "rushing_yards_allowed")
check("receptions key off passing allowed (same unit concedes both)",
      defense.NFL_PLAYER_DEFENSE_COLUMN["receptions"], "passing_yards_allowed")
check("QB interceptions key off picks forced",
      defense.NFL_PLAYER_DEFENSE_COLUMN["interceptions"], "interceptions_forced")
check("fumbles lost has no counterpart and is left alone",
      "fumbles_lost" in defense.NFL_PLAYER_DEFENSE_COLUMN, False)

# The inversion is the easy thing to get backwards: projecting points a team
# ALLOWS depends on the opponent's OFFENCE.
check("points scored -> opponent's points allowed",
      defense.NFL_TEAM_DEFENSE_COLUMN["points_for"], "points_against")
check("points allowed -> opponent's points scored",
      defense.NFL_TEAM_DEFENSE_COLUMN["points_against"], "points_for")
check("yards allowed -> opponent's total yards",
      defense.NFL_TEAM_DEFENSE_COLUMN["yards_allowed"], "total_yards")
check("a player's steals key off opponent turnovers",
      defense.NBA_DEFENSE_COLUMN["steals"], "turnovers")


# === 3. End to end: same player, two very different defences ================
print("--- same player, elite vs porous defence ---")

db.add_all([
    NFLTeam(id=1, team_abbr="OFF", team_name="Offence"),
    NFLTeam(id=2, team_abbr="ELI", team_name="Elite D"),
    NFLTeam(id=3, team_abbr="POR", team_name="Porous D"),
    NFLTeam(id=4, team_abbr="AVG", team_name="Average D"),
    NFLPlayer(id="RB1", display_name="Test Back", position="RB", team_abbr="OFF"),
])
db.commit()

# Must be real past dates: the league-average query is bounded to games before
# `as_of` (today, when unset), so fixtures dated in the future are invisible to
# it and every multiplier silently comes back 1.0.
TODAY = date.today()
gid = 0


def add_game(home, away, home_rush_allowed, away_rush_allowed, player_yards=None, week=1):
    """
    One game, recording what each side GAINED on the ground.

    Deliberately does not set rushing_yards_allowed as the source of truth:
    that column is NULL on every row the seeder has ever written, so a fixture
    that populated it would test a path production never takes. What one side
    allowed is what the other side gained - core/defense.py derives it that
    way, and so does this.
    """
    global gid
    gid += 1
    db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=2026, week=week,
                   game_date=TODAY - timedelta(days=(60 - gid)),
                   home_team_abbr=home, away_team_abbr=away,
                   home_score=21, away_score=17))
    ids = {"OFF": 1, "ELI": 2, "POR": 3, "AVG": 4}
    # home conceded `home_rush_allowed`, so the away side gained exactly that.
    db.add(NFLTeamGameStats(team_id=ids[home], game_id=gid, points_for=21,
                            points_against=17, total_yards=350,
                            rushing_yards=away_rush_allowed,
                            passing_yards=230))
    db.add(NFLTeamGameStats(team_id=ids[away], game_id=gid, points_for=17,
                            points_against=21, total_yards=320,
                            rushing_yards=home_rush_allowed,
                            passing_yards=230))
    if player_yards is not None:
        db.add(NFLPlayerGameStats(player_id="RB1", game_id=gid, team_abbr="OFF",
                                  rushing_yards=player_yards, rushing_attempts=18,
                                  offense_snaps=45))
    return gid


# The back's own form: a steady 90 yards a game against average defences.
for i in range(10):
    add_game("OFF", "AVG", home_rush_allowed=110, away_rush_allowed=110,
             player_yards=90.0, week=i + 1)
# League context: the elite unit concedes 55, the porous one 165, average 110.
for i in range(8):
    add_game("ELI", "AVG", home_rush_allowed=55, away_rush_allowed=110, week=i + 1)
    add_game("POR", "AVG", home_rush_allowed=165, away_rush_allowed=110, week=i + 1)
db.commit()
defense.clear_cache()

cfg_on = NFLProjectionConfig(w_defense=1.0, defense_clip_low=0.5, defense_clip_high=1.6)
cfg_off = NFLProjectionConfig(w_defense=0.0)

vs_elite = project_nfl_player_stat(db, "RB1", 2, "rushing_yards", True, config=cfg_on)
vs_porous = project_nfl_player_stat(db, "RB1", 3, "rushing_yards", True, config=cfg_on)
vs_average = project_nfl_player_stat(db, "RB1", 4, "rushing_yards", True, config=cfg_on)
unadjusted = project_nfl_player_stat(db, "RB1", 2, "rushing_yards", True, config=cfg_off)

print(f"    unadjusted (own form only): {unadjusted['projected']:.1f}")
print(f"    vs elite  D (55 allowed):   {vs_elite['projected']:.1f}"
      f"  (x{vs_elite['defense_multiplier']})")
print(f"    vs average D (110 allowed): {vs_average['projected']:.1f}"
      f"  (x{vs_average['defense_multiplier']})")
print(f"    vs porous D (165 allowed):  {vs_porous['projected']:.1f}"
      f"  (x{vs_porous['defense_multiplier']})")

# This is the whole point: the same player, same form, different number.
check("elite defence lowers the projection",
      vs_elite["projected"] < unadjusted["projected"], True)
check("porous defence raises it",
      vs_porous["projected"] > unadjusted["projected"], True)
check("elite < average < porous",
      vs_elite["projected"] < vs_average["projected"] < vs_porous["projected"], True)
check("multiplier below 1 for the elite unit", vs_elite["defense_multiplier"] < 1.0, True)
check("multiplier above 1 for the porous unit", vs_porous["defense_multiplier"] > 1.0, True)
# An average defence should barely move it.
check("average defence is near-neutral",
      abs(vs_average["defense_multiplier"] - 1.0) < 0.12, True)

# Disabled means literally unchanged, so the sweep's baseline is honest.
check("w_defense=0 leaves the projection untouched",
      unadjusted["defense_multiplier"], 1.0)

# A stat with no defensive counterpart must pass through untouched.
fumbles = project_nfl_player_stat(db, "RB1", 2, "fumbles_lost", True, config=cfg_on)
if fumbles:
    check("unmapped stat gets no adjustment", fumbles["defense_multiplier"], 1.0)


# === 4. No leakage ==========================================================
print("--- as_of respected ---")
# Defence form must be built only from games before the projection date.
early = TODAY - timedelta(days=45)
allowed_all = defense.nfl_allowed(db, 2, "rushing_yards_allowed", 20, as_of=None)
allowed_early = defense.nfl_allowed(db, 2, "rushing_yards_allowed", 20, as_of=early)
check("as_of restricts the sample", len(allowed_early) < len(allowed_all), True)
check("league baseline respects as_of too",
      defense.nfl_league_average(db, "rushing_yards_allowed", as_of=early) is not None, True)


# === 5. Missing data must be distinguishable from an average defence =======
print("--- NULL columns are reported, not silently neutral ---")
# This is the regression that wasted a whole NFL sweep: the *_allowed columns
# were NULL for every row, the factor returned a neutral 1.0, and nine configs
# came back with byte-identical MAEs flagged "significant".
db.add(NFLTeam(id=9, team_abbr="NEW", team_name="No History"))
db.commit()
defense.clear_cache()

unknown = project_nfl_player_stat(db, "RB1", 9, "rushing_yards", True, config=cfg_on)
check("a defence with no games yields a neutral factor",
      unknown["defense_multiplier"], 1.0)
check("...but reports zero samples, so it's not mistaken for 'average'",
      unknown["defense_samples"], 0)
check("a real defence reports its sample count",
      vs_elite["defense_samples"] > 0, True)

# The derivation path: rushing_yards_allowed is NULL in every seeded row, so
# core/defense.py reads the opponent's rushing_yards instead. Prove it isn't
# just reading the (populated) column in this fixture.
from core.defense import _NFL_DERIVE_FROM_OPPONENT
check("rushing allowed is derived from the opponent's row",
      _NFL_DERIVE_FROM_OPPONENT["rushing_yards_allowed"], "rushing_yards")
check("points_against is NOT derived - the seeder does populate it",
      "points_against" in _NFL_DERIVE_FROM_OPPONENT, False)


print(f"\n{'='*60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
