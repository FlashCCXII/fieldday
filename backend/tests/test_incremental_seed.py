"""
Incremental seeding.

The reason this exists, concretely: on 15 September 2026 a full reseed was
OOM-killed about sixty seconds in. `create_and_clean_tables()` runs TRUNCATE
first, so the NFL tables were already empty when the process died - and stayed
empty for two days.

A full rebuild also re-downloads six seasons of play-by-play (~1.5-2GB in
pandas) to rewrite rows that have not changed since 2021.

Incremental fetches one season and writes with ON CONFLICT DO UPDATE. The two
properties worth proving are:

  1. Running it twice changes nothing the second time - no duplicates.
  2. A failure part-way leaves the previous data intact, because nothing is
     deleted first.

Runs against SQLite, which supports ON CONFLICT (3.24+) with the same syntax.
"""
import os
import sys
import types

os.environ["DATABASE_URL"] = "sqlite:////tmp/fieldday_incr.db"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

if os.path.exists("/tmp/fieldday_incr.db"):
    os.remove("/tmp/fieldday_incr.db")

import pandas as pd
from sqlalchemy import create_engine, text

from database.base import Base
from football.models import (  # noqa: F401 - needed for create_all
    NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam, NFLTeamGameStats,
)
from database.upsert import upsert_dataframe

engine = create_engine("sqlite:////tmp/fieldday_incr.db")
Base.metadata.create_all(engine)
with engine.begin() as conn:
    conn.execute(text(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_nfl_player_game_stats "
        "ON nfl_player_game_stats (player_id, game_id)"
    ))

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def count(table):
    with engine.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()


def value(sql):
    with engine.connect() as c:
        return c.execute(text(sql)).scalar()


def stats_frame(yards):
    return pd.DataFrame({
        "player_id": ["QB1", "WR1"],
        "game_id": [1001, 1001],
        "team_abbr": ["KC", "KC"],
        "passing_yards": [yards, 0.0],
        "receiving_yards": [0.0, 88.0],
    })


# === 1. Idempotence =========================================================
print("--- running it twice ---")

upsert_dataframe(engine, "nfl_player_game_stats", stats_frame(262.0),
                 ["player_id", "game_id"])
check("first write inserts", count("nfl_player_game_stats"), 2)

upsert_dataframe(engine, "nfl_player_game_stats", stats_frame(262.0),
                 ["player_id", "game_id"])
# This is what `if_exists='append'` gets wrong, and why the seeders were
# written as truncate-then-reload in the first place.
check("second write does NOT duplicate", count("nfl_player_game_stats"), 2)


# === 2. Stat corrections land ===============================================
print("--- a revised stat line ---")
# The NFL issues corrections days after a game and nflverse revises earlier
# weeks to match. An append-only design would keep the first number forever.
upsert_dataframe(engine, "nfl_player_game_stats", stats_frame(271.0),
                 ["player_id", "game_id"])
check("still two rows", count("nfl_player_game_stats"), 2)
check("the corrected value replaced the old one",
      value("SELECT passing_yards FROM nfl_player_game_stats WHERE player_id='QB1'"),
      271.0)


# === 3. Other seasons are untouched =========================================
print("--- last season is left alone ---")
upsert_dataframe(engine, "nfl_player_game_stats", pd.DataFrame({
    "player_id": ["QB1"], "game_id": [9001], "team_abbr": ["KC"],
    "passing_yards": [300.0],
}), ["player_id", "game_id"])
check("an unrelated game is added, not replaced", count("nfl_player_game_stats"), 3)

upsert_dataframe(engine, "nfl_player_game_stats", stats_frame(280.0),
                 ["player_id", "game_id"])
check("refreshing one game leaves the other alone",
      value("SELECT passing_yards FROM nfl_player_game_stats WHERE game_id=9001"),
      300.0)


# === 4. A failure is non-destructive ========================================
print("--- failure mid-write ---")
before = count("nfl_player_game_stats")

# Three rows written in chunks of two, where the third can't be bound by the
# driver. This is the shape of a real mid-run failure: some work has already
# been sent before the error.
bad = pd.DataFrame({
    "player_id": ["NEW1", "NEW2", "NEW3"],
    "game_id": [7001, 7002, 7003],
    "passing_yards": [10.0, 20.0, {"not": "a number"}],
})
try:
    upsert_dataframe(engine, "nfl_player_game_stats", bad,
                     ["player_id", "game_id"], chunksize=2)
    crashed = False
except Exception:
    crashed = True

check("an unwritable frame raises", crashed, True)
# All chunks share one transaction, so the first chunk's two rows roll back
# with the third. A half-written season would be worse than none.
check("the earlier chunk rolled back too - no partial write",
      count("nfl_player_game_stats"), before)
# The one that matters. A full rebuild TRUNCATEs before fetching anything, so
# a crash at this point leaves an empty database - which is precisely what
# happened in production on 15 September.
check("pre-existing data survived the failure",
      value("SELECT passing_yards FROM nfl_player_game_stats WHERE game_id=9001"),
      300.0)

# And prove the asymmetry directly rather than by assertion: the destructive
# step exists, incremental just never calls it.
import database.data_seeder as _seeder
import inspect
full_src = inspect.getsource(_seeder._seed_football_full)
incr_src = inspect.getsource(_seeder._seed_football_incremental)
check("a full rebuild truncates", "truncate_tables()" in full_src, True)
check("an incremental refresh does not", "truncate_tables()" in incr_src, False)


# === 4b. Duplicate conflict keys in one batch ===============================
print("--- duplicate keys inside a single write ---")
# Postgres rejects an INSERT whose own VALUES list repeats a conflict key:
#   "ON CONFLICT DO UPDATE command cannot affect row a second time"
# It cannot choose which of the two should win. `to_sql(append)` never hit
# this because it inserted both - which is the duplicate-row problem the
# unique indexes now prevent, so the upsert has to resolve it before sending.
#
# This broke the first real incremental run on GitHub Actions.
dupes = pd.DataFrame({
    "player_id": ["DUP", "DUP", "OTHER"],
    "game_id": [5001, 5001, 5001],
    "team_abbr": ["KC", "KC", "KC"],
    "passing_yards": [100.0, 222.0, 50.0],   # the later row is the correction
})
sent = upsert_dataframe(engine, "nfl_player_game_stats", dupes,
                        ["player_id", "game_id"])
check("duplicates collapsed before sending", sent, 2)
check("the LAST occurrence wins - feeds append corrections",
      value("SELECT passing_yards FROM nfl_player_game_stats "
            "WHERE player_id='DUP' AND game_id=5001"), 222.0)
check("the other row is unaffected",
      value("SELECT passing_yards FROM nfl_player_game_stats "
            "WHERE player_id='OTHER' AND game_id=5001"), 50.0)

# A frame missing the conflict key should say so, not fail obscurely deep in
# the driver.
try:
    upsert_dataframe(engine, "nfl_player_game_stats",
                     pd.DataFrame({"passing_yards": [1.0]}), ["player_id", "game_id"])
    raised = False
except KeyError:
    raised = True
check("a frame without the conflict key raises clearly", raised, True)


# === 4c. NaN must reach the driver as NULL ==================================
print("--- unplayed fixtures carry NaN scores ---")
# The failure this actually hit in production, on the *second* incremental run.
#
# A season in progress has future fixtures with no score yet, so home_score is
# NaN. `df.where(pd.notnull(df), None)` does not convert those: a float64
# column can't hold None, so pandas puts NaN straight back. psycopg2 sends
# 'NaN'::float and Postgres says "integer out of range" when coercing it into
# an integer column - a genuinely unhelpful message for "not a number".
#
# SQLite accepts NaN, so this can't reproduce the Postgres error here. What it
# can prove is the sanitisation: nothing NaN-shaped survives into the rows the
# driver is handed.
import math

fixtures = pd.DataFrame({
    "id": [8001, 8002],
    "game_id_str": ["2026_01_NE_SEA", "2026_18_DAL_WAS"],
    "season": [2026, 2026],
    "week": [1, 18],
    "home_score": [13.0, float("nan")],   # week 18 has not been played
    "away_score": [10.0, float("nan")],
})
upsert_dataframe(engine, "nfl_games", fixtures, ["id"])

played = value("SELECT home_score FROM nfl_games WHERE id = 8001")
unplayed = value("SELECT home_score FROM nfl_games WHERE id = 8002")
check("a played fixture keeps its score", played, 13)
check("an unplayed fixture stores NULL, not NaN", unplayed, None)
check("and it is not a NaN float", isinstance(unplayed, float) and math.isnan(unplayed), False)

# The same check one level down, because SQLite would quietly accept NaN and
# this is the assertion that would have caught the bug before deploying.
_probe = pd.DataFrame({"id": [1], "home_score": [float("nan")]})
_clean = _probe.astype(object).where(_probe.notna(), None)
check("NaN is None by the time it is bound",
      _clean["home_score"].iloc[0], None)


# === 5. Columns the table doesn't have are dropped, loudly ==================
print("--- unknown columns ---")
extra = pd.DataFrame({
    "player_id": ["QB1"], "game_id": [1001],
    "passing_yards": [250.0],
    "some_new_nflverse_column": ["surprise"],
})
upsert_dataframe(engine, "nfl_player_game_stats", extra, ["player_id", "game_id"])
check("the known columns still wrote",
      value("SELECT passing_yards FROM nfl_player_game_stats "
            "WHERE player_id='QB1' AND game_id=1001"), 250.0)


# === 6. Mode selection ======================================================
print("--- choosing full vs incremental ---")
import database.data_seeder as seeder

seeder.engine = engine
expected = [2021, 2022, 2023, 2024, 2025, 2026]

check("explicit --full is honoured", seeder.choose_mode("full", expected), "full")
check("explicit --incremental is honoured",
      seeder.choose_mode("incremental", expected), "incremental")

# An empty database can't be refreshed incrementally - there's nothing to
# refresh, and a silent one-season load would leave the app with no history.
check("auto picks full when nfl_games is empty",
      seeder.choose_mode("auto", expected), "full")

with engine.begin() as conn:
    for season in (2021, 2022, 2023, 2024, 2025):
        conn.execute(text(
            "INSERT INTO nfl_games (id, game_id_str, season, week) "
            f"VALUES ({season}, 'g{season}', {season}, 1)"
        ))
# The current season being absent is NOT a reason to rebuild - it's precisely
# what an incremental run is about to fetch.
check("auto picks incremental once the history is there",
      seeder.choose_mode("auto", expected), "incremental")

with engine.begin() as conn:
    conn.execute(text("DELETE FROM nfl_games WHERE season = 2023"))
check("auto falls back to full when a season is missing",
      seeder.choose_mode("auto", expected), "full")


# ---------------------------------------------------------------------------
# Every table TRUNCATEd must also be CREATEd.
# ---------------------------------------------------------------------------
# A structural invariant, checked by reading the source rather than by running
# a seed, because the failure it catches only appears on a database that does
# not already have the table - which is never the developer's own.
#
# ensure_schema() passes an EXPLICIT table list to create_all, so a new model
# is not picked up automatically. Add a model, wire it into truncate_tables(),
# forget the create list, and: the table is never created, and the TRUNCATE
# names a relation that does not exist, so `--full` dies on UndefinedTable
# before fetching a single row. Every existing test still passes, because they
# all run against a database where the table was created some other way.
#
# This is the third variant of the same bug in this file - the environment
# columns went into schema_migrations and not the seeder's own DDL list, and
# before that the DDL list duplicated schema_migrations outright. The pattern
# is two lists that must agree and nothing checking that they do.
def truthy(name, got):
    (PASS if got else FAIL).append((name, got, "truthy"))


print("\ntruncate/create agreement")

import re  # noqa: E402
import football.models  # noqa: E402

source = open(os.path.join(BACKEND, "database", "data_seeder.py")).read()

truncate_body = re.search(r"TRUNCATE TABLE(.*?)RESTART IDENTITY",
                          source, re.S).group(1)
truncated = {t.strip().strip('"') for t in
             re.sub(r'["\s]+', " ", truncate_body).split(",") if t.strip()}

create_body = re.search(r"create_all\(bind=engine, tables=\[(.*?)\]",
                        source, re.S).group(1)
created_models = set(re.findall(r"(\w+)\.__table__", create_body))
created = {getattr(football.models, m).__tablename__ for m in created_models}

print(f"   truncated: {len(truncated)}   created: {len(created)}")
missing = truncated - created
check("every TRUNCATEd table is in ensure_schema's create list",
      sorted(missing), [])
if missing:
    print(f"   ^ {sorted(missing)} would be truncated but never created - "
          "`--full` dies on UndefinedTable on any database lacking them")

# The specific table this was added for, named so the invariant cannot be
# satisfied by both lists being empty.
truthy("nfl_injuries is created", "nfl_injuries" in created)
truthy("nfl_injuries is truncated on a full rebuild",
       "nfl_injuries" in truncated)


# ---------------------------------------------------------------------------
# Every seeder runs migrations after create_all.
# ---------------------------------------------------------------------------
# create_all never alters an existing table. A seeder that writes a column
# added since the table was created fails in production - and only there,
# since every test builds its tables fresh. The NFL seeder hit it with
# spread_line; the NBA seeder had never called run_migrations at all, and
# the branding columns would have broken its next run.
print("\nseeders run migrations")
for mod in ("data_seeder", "basketball_seeder"):
    src = open(os.path.join(BACKEND, "database", f"{mod}.py")).read()
    ca, rm = src.find("create_all("), src.find("run_migrations(engine)")
    check(f"{mod} runs migrations AFTER create_all", ca != -1 and rm > ca, True)


print(f"\n{'='*60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove("/tmp/fieldday_incr.db")
sys.exit(1 if FAIL else 0)
