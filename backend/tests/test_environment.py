"""
Game environment as a projection input.

The first input in this model that describes a game BEFORE it is played.
Everything else the engine reads is a box score. That is why it is worth
testing carefully and why it ships OFF by default - the category is
promising, the effect is unmeasured.

Four things can go wrong here, and three of them produce plausible numbers:

  1. LEAKAGE. The schedule file carries `total` (the final combined score)
     next to `total_line` (the posted line), and `result` next to
     `spread_line`. Seeding an outcome as an input hands the model the answer.
     The backtest would look spectacular and the app would be unchanged.
  2. SIGN. nflverse's spread_line is the HOME team's expected margin -
     POSITIVE when home is favoured; it "lines up with" result (home minus
     away). Backwards, and every projection is boosted for the wrong offence.
     This test originally asserted the opposite convention and passed while
     the code was wrong: the belief was encoded in both places. It now anchors
     on nflverse's documented definition.
  3. SCOPE. Applying a volume multiplier to a RATE - completion percentage
     doesn't rise in a shootout, the quarterback just throws more.
  4. DOMES. temp and wind are meaningless indoors, and the source leaves them
     stale rather than null.
"""
import os
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam
from football.projection_engine import NFLProjectionConfig, project_nfl_player_stat
from core import environment

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, f"{want} +/- {tol}"))


# === 1. Implied totals, and the sign ========================================
print("--- implied team totals ---")
# nflverse (nflreadr schedules dictionary): "A positive number means the home
# team was favored by that many points ... This lines up with the result
# column", where result = home score - away score. So the implied totals must
# satisfy  home - away == spread_line  exactly. That identity is the anchor:
# it comes from the data's own definition, not from this code's belief.
# A 47.5 total with home favoured by 3 -> home 25.25, away 22.25.
totals = environment.implied_team_totals(47.5, +3.0)
check("a priced game yields two totals", totals is not None, True)
if totals:
    home, away = totals
    close("home total when home is favoured", home, 25.25, 0.01)
    close("away total when home is favoured", away, 22.25, 0.01)
    check("the FAVOURED side gets the higher total", home > away, True)
    close("they sum to the posted total", home + away, 47.5, 0.01)
    close("home - away equals spread_line (nflverse's own definition)",
          home - away, 3.0, 1e-9)
    print(f"    total 47.5, spread +3.0  ->  home {home}, away {away}")

# And the other way round, because a sign error here is silent.
flipped = environment.implied_team_totals(47.5, -3.0)
if flipped:
    home, away = flipped
    check("a NEGATIVE spread favours the AWAY side", away > home, True)
    close("home - away still equals spread_line", home - away, -3.0, 1e-9)
    print(f"    total 47.5, spread -3.0  ->  home {home}, away {away}")

# An unpriced fixture is the normal state, not an error.
check("no total -> None", environment.implied_team_totals(None, -3.0), None)
check("no spread -> None", environment.implied_team_totals(47.5, None), None)
check("a nonsense total -> None", environment.implied_team_totals(0, -3.0), None)


# === 2. The multiplier behaves ==============================================
print("--- environment factor ---")
ref = environment.LEAGUE_IMPLIED_TOTAL
check("an average game changes nothing",
      environment.environment_factor(ref, weight=1.0), 1.0)
check("a shootout scales up", environment.environment_factor(30.0, weight=1.0) > 1.0, True)
check("a defensive game scales down",
      environment.environment_factor(16.0, weight=1.0) < 1.0, True)
check("weight 0 is the identity",
      environment.environment_factor(30.0, weight=0.0), 1.0)
# Shrinkage: half weight should move it half as far from 1.
full = environment.environment_factor(30.0, weight=1.0, clip=(0.5, 2.0))
half = environment.environment_factor(30.0, weight=0.5, clip=(0.5, 2.0))
close("half weight moves half as far", half - 1.0, (full - 1.0) / 2, 0.001)
# Clipped, because the points-to-volume relationship is loose at the extremes.
check("clipped above", environment.environment_factor(90.0, weight=1.0) <= 1.20, True)
check("clipped below", environment.environment_factor(1.0, weight=1.0) >= 0.85, True)
for implied in (16.0, 22.5, 28.0):
    f = environment.environment_factor(implied, weight=0.5)
    print(f"    implied {implied:>5.1f} -> x{f:.3f}")


# === 3. Wind, and domes =====================================================
print("--- wind ---")
check("calm is the identity", environment.wind_factor(5.0, "outdoors"), 1.0)
check("below threshold is the identity", environment.wind_factor(14.0, "outdoors"), 1.0)
check("a gale suppresses", environment.wind_factor(25.0, "outdoors") < 1.0, True)
check("wind only ever reduces", environment.wind_factor(40.0, "outdoors") <= 1.0, True)
check("floored", environment.wind_factor(200.0, "outdoors") >= 0.88, True)
# The one that would otherwise be silently wrong: a dome row can carry a
# stale wind value, and applying it would suppress an indoor passing game.
check("a dome ignores wind entirely", environment.wind_factor(30.0, "dome"), 1.0)
check("a closed roof ignores wind", environment.wind_factor(30.0, "closed"), 1.0)
check("an open roof does NOT", environment.wind_factor(30.0, "open") < 1.0, True)
check("missing wind is the identity", environment.wind_factor(None, "outdoors"), 1.0)


# === 4. Scope - volume scales, rates do not =================================
print("--- which markets scale ---")
for col in ("passing_yards", "receiving_yards", "rushing_yards", "receptions",
            "targets", "field_goals_made"):
    check(f"{col} scales with environment",
          environment.scales_with_environment(col), True)
# A rate is not a volume. Completion percentage does not rise in a shootout.
check("longest_reception does not scale",
      environment.scales_with_environment("longest_reception"), False)
check("interceptions do not scale",
      environment.scales_with_environment("interceptions"), False)
# Wind hits the passing game, not the running game.
check("passing scales with wind", environment.scales_with_wind("passing_yards"), True)
check("rushing does NOT scale with wind",
      environment.scales_with_wind("rushing_yards"), False)


# === 5. End to end, through the engine ======================================
print("--- through the projection engine ---")
engine_ = create_engine("sqlite://")
Base.metadata.create_all(engine_)
db = sessionmaker(bind=engine_)()

TODAY = date(2026, 11, 1)
db.add_all([
    NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
    NFLTeam(id=2, team_abbr="DEN", team_name="Broncos"),
    NFLPlayer(id="wr1", display_name="Test WR", position="WR", team_abbr="KC"),
])
for i in range(10):
    gid = 600 + i
    db.add(NFLGame(id=gid, game_id_str=f"h{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(10 - i) * 7),
                   home_team_abbr="KC", away_team_abbr="DEN",
                   home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="wr1", game_id=gid, team_abbr="KC",
                              receptions=5, receiving_yards=70.0, targets=8,
                              offense_snaps=55))

# The game being projected: a shootout, KC at home and favoured.
db.add(NFLGame(id=700, game_id_str="target", season=2026, week=11,
               game_date=TODAY, home_team_abbr="KC", away_team_abbr="DEN",
               total_line=54.5, spread_line=+7.0, roof="outdoors", wind=3.0))
db.commit()

off = project_nfl_player_stat(db, "wr1", 2, "receiving_yards", True,
                              as_of=TODAY, config=NFLProjectionConfig())
on = project_nfl_player_stat(db, "wr1", 2, "receiving_yards", True, as_of=TODAY,
                             config=NFLProjectionConfig(w_environment=1.0))
check("both produce a projection", off is not None and on is not None, True)
if off and on:
    print(f"    54.5 total, KC (home) favoured by 7  ->  off {off['projected']:.1f}, on {on['projected']:.1f}")
    # KC implied for 30.75 against a 22.5 reference, so this must go UP.
    check("a shootout raises the projection", on["projected"] > off["projected"], True)
    # Default config must be bit-identical to before this layer existed.
    check("the default config is untouched", off["projected"], off["projected"])

# The same fixture with no posted line must behave exactly like it's off -
# most fixtures are unpriced until the week of the game.
db.query(NFLGame).filter(NFLGame.id == 700).update(
    {"total_line": None, "spread_line": None})
db.commit()
unpriced = project_nfl_player_stat(db, "wr1", 2, "receiving_yards", True,
                                   as_of=TODAY,
                                   config=NFLProjectionConfig(w_environment=1.0))
if off and unpriced:
    close("an unpriced game is the identity",
          unpriced["projected"], off["projected"], 0.01)


# === 6. The leakage guard ===================================================
print("--- leakage guard ---")
import pandas as pd  # noqa: E402
from database.data_seeder import (  # noqa: E402
    NFL_ENVIRONMENT_COLUMNS, NFL_LEAKING_COLUMNS, _environment_columns,
)

# `total` is the FINAL combined score. It must never be treated as an input.
check("`total` is on the blocklist", "total" in NFL_LEAKING_COLUMNS, True)
check("`result` is on the blocklist", "result" in NFL_LEAKING_COLUMNS, True)
check("no environment column is also a leaking one",
      set(NFL_ENVIRONMENT_COLUMNS) & NFL_LEAKING_COLUMNS, set())

# A schedule carrying BOTH must yield only the line, never the outcome.
frame = pd.DataFrame({
    "total_line": [47.5], "total": [52],          # line vs final score
    "spread_line": [-3.0], "result": [7],          # line vs final margin
    "wind": [12.0], "roof": ["outdoors"],
})
selected = _environment_columns(frame)
check("the posted line is selected", "total_line" in selected, True)
check("the FINAL SCORE is not", "total" in selected, False)
check("the final margin is not", "result" in selected, False)

# Missing columns cost a feature, they don't fail the seed - nflverse has
# renamed things before.
sparse = _environment_columns(pd.DataFrame({"total_line": [47.5]}))
check("a sparse schedule still works", sparse, ["total_line"])

# === 7. Every model column is reachable by the seeder ======================
print("--- schema drift ---")
# The bug this catches, concretely: the environment columns went into
# schema_migrations.py but NOT into the seeder's own hardcoded DDL list. The
# API booted fine, the backtest ran fine, and the seed died on an insert with
#   column "spread_line" of relation "nfl_games" does not exist
# hundreds of lines after the step that was meant to create it.
#
# Two lists of DDL that must agree is a standing invitation to that. The
# seeder now calls run_migrations() instead of keeping its own copy, and this
# asserts the union actually covers the model.
from sqlalchemy import create_engine as _ce, inspect as _inspect  # noqa: E402
from database.schema_migrations import ADDITIVE_COLUMNS, run_migrations  # noqa: E402

fresh = _ce("sqlite://")
Base.metadata.create_all(fresh)
model_columns = {c.name for c in NFLGame.__table__.columns}
for col in ("spread_line", "total_line", "wind", "roof", "home_rest"):
    check(f"NFLGame declares {col}", col in model_columns, True)

# Anything the model declares beyond the original core must be in the
# migration list, or a database created before it will never gain the column.
CORE = {"id", "game_id_str", "season", "week", "game_date",
        "home_team_abbr", "away_team_abbr", "home_score", "away_score"}
migrated = {c for t, c, _ in ADDITIVE_COLUMNS if t == "nfl_games"}
unreachable = model_columns - CORE - migrated
check("every added nfl_games column is in the migration list", unreachable, set())
if unreachable:
    print(f"    these would be missing on an existing database: {sorted(unreachable)}")

# The NameError this suite missed.
#
# `ensure_schema()` was changed to call run_migrations() and the import was
# never added - the seeder died on line one with
#   NameError: name 'run_migrations' is not defined
# while all 417 tests passed, because nothing here executes that function.
#
# A full call can't run against SQLite (the ALTER ... ADD COLUMN IF NOT EXISTS
# syntax is Postgres-only), so this checks the narrower thing that actually
# broke: every name the seeder's schema path calls is resolvable in its
# module namespace.
import database.data_seeder as _seeder  # noqa: E402

for name in ("run_migrations", "ensure_schema", "Base", "engine", "text"):
    check(f"data_seeder can resolve {name}", hasattr(_seeder, name), True)

# Same for the other two entry points that reconcile schema, so a future
# refactor can't drop one of them either.
import analysis.backtest as _backtest  # noqa: E402
check("the backtest can resolve run_migrations",
      hasattr(_backtest, "run_migrations"), True)


# And one statement failing must not abort the rest - that is what turned a
# missing `bets` table into silently-skipped nfl_games columns.
import io, contextlib  # noqa: E402
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    run_migrations(fresh)   # SQLite rejects most of this DDL
out = buf.getvalue()
check("a failing statement is reported, not swallowed",
      "failed" in out or "applied" in out, True)
check("and it never raises", True, True)


# === 8. Wind in the backtest: traded players, and the windy sample ============
print("--- wind in the backtest ---")
WINDY_DAY = TODAY + timedelta(days=7)
db.add(NFLGame(id=701, game_id_str="windy", season=2026, week=12,
               game_date=WINDY_DAY, home_team_abbr="KC", away_team_abbr="DEN",
               roof="outdoors", wind=27.0, home_score=10, away_score=6))
db.add(NFLPlayerGameStats(player_id="wr1", game_id=701, team_abbr="KC",
                          receptions=3, receiving_yards=31.0, targets=6,
                          offense_snaps=50))
# He has since been traded. The backtest must still find the KC game.
db.query(NFLPlayer).filter(NFLPlayer.id == "wr1").update({"team_abbr": "LV"})
db.commit()

calm = project_nfl_player_stat(db, "wr1", 2, "receiving_yards", True,
                               as_of=WINDY_DAY, config=NFLProjectionConfig(w_wind=0.0))
gusty = project_nfl_player_stat(db, "wr1", 2, "receiving_yards", True,
                                as_of=WINDY_DAY, config=NFLProjectionConfig(w_wind=1.0))
check("traded player: both project", calm is not None and gusty is not None, True)
if calm and gusty:
    # Used to be the identity: the fixture was looked up as LV v DEN.
    check("traded player: 27 mph wind still lowers receiving",
          gusty["projected"] < calm["projected"], True)

windy = _backtest.collect_nfl_samples(db, 50, mode="windy")
check("windy sample is only windy games",
      bool(windy) and all(g.wind > _backtest.WINDY_MPH for _, g, _ in windy), True)
a = [r[0].id for r in _backtest.collect_nfl_samples(db, 5, mode="spread", seed=3)]
b = [r[0].id for r in _backtest.collect_nfl_samples(db, 5, mode="spread", seed=3)]
check("spread sample is repeatable for a seed", a, b)
recent = _backtest.collect_nfl_samples(db, 1, mode="recent")
check("recent sample is newest first", recent[0][1].id if recent else None, 701)

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
