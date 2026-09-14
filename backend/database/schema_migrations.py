# backend/database/schema_migrations.py
#
# Idempotent, additive schema repairs run at startup.
#
# Why this exists: the app creates its schema with SQLAlchemy's create_all(),
# which creates MISSING TABLES but never alters an existing one. Adding a column
# to a model is therefore invisible to any database that already has the table -
# the app starts fine and then fails on the first query that selects the new
# column (`UndefinedColumn`). The seeders already carry the same kind of
# self-heal for the stats tables; this covers the ones the API owns.
#
# Deliberately limited to ADD COLUMN / ADD VALUE / CREATE INDEX, all guarded by
# IF NOT EXISTS. Nothing here drops or rewrites data, so it is safe to run on
# every boot. If this project ever needs a destructive or ordering-sensitive
# change, that is the point to bring in Alembic rather than extend this file.

from sqlalchemy import text


# (table, column, type) - applied as ALTER TABLE ... ADD COLUMN IF NOT EXISTS.
ADDITIVE_COLUMNS = [
    ("bets", "basketball_game_id", "INTEGER"),
    ("bets", "nfl_game_id", "INTEGER"),
    ("bets", "actual_value", "DOUBLE PRECISION"),
    ("bets", "settled_at", "TIMESTAMP WITH TIME ZONE"),
    ("bets", "settled_by", "VARCHAR"),
]

INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_bets_user_status ON bets (user_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_seed_runs_started ON seed_runs (started_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_bets_basketball_game_id ON bets (basketball_game_id)",
    "CREATE INDEX IF NOT EXISTS ix_bets_nfl_game_id ON bets (nfl_game_id)",
]

# Foreign keys from `bets` into the seeded reference tables, dropped on sight.
#
# This is the one non-additive step here, and it is a data-safety fix rather
# than a schema preference. Both seeders clear their tables with
# TRUNCATE ... CASCADE, and Postgres propagates that CASCADE to every table
# holding an FK into them - so `bets` was being truncated as collateral on every
# single reseed. The user's tracked history disappeared and nothing reported it.
#
# The names below are Postgres's default constraint naming
# (<table>_<column>_fkey). DROP CONSTRAINT IF EXISTS makes this a no-op on a
# database that never had them, or has already had them dropped.
DROP_CONSTRAINTS = [
    ("bets", "bets_basketball_player_id_fkey"),
    ("bets", "bets_basketball_team_id_fkey"),
    ("bets", "bets_nfl_player_id_fkey"),
    ("bets", "bets_nfl_team_id_fkey"),
    ("bets", "bets_basketball_game_id_fkey"),
    ("bets", "bets_nfl_game_id_fkey"),
]

# Values added to an existing Postgres ENUM type. SQLAlchemy's Enum maps to a
# native Postgres type, so a new member of the Python enum is a type change the
# database doesn't know about - inserting it raises InvalidTextRepresentation.
#
# ALTER TYPE ... ADD VALUE cannot run inside a transaction block on older
# Postgres, hence the AUTOCOMMIT isolation level below.
ENUM_VALUES = [
    ("betstatus", "VOID"),
]


def run_migrations(engine) -> None:
    """
    Apply additive schema fixes. Never raises - a failure here should surface as
    a warning rather than stopping the app from booting, because the most likely
    cause is a database that is briefly unreachable, not a broken schema.
    """
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            for table, column, coltype in ADDITIVE_COLUMNS:
                conn.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {coltype}")
                )

            for table, constraint in DROP_CONSTRAINTS:
                conn.execute(
                    text(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {constraint}")
                )

            for statement in INDEXES:
                conn.execute(text(statement))

            for type_name, value in ENUM_VALUES:
                # IF NOT EXISTS on ADD VALUE needs Postgres 12+; both Render and
                # the local docker-compose image are well past that.
                conn.execute(
                    text(f"ALTER TYPE {type_name} ADD VALUE IF NOT EXISTS '{value}'")
                )

        print("✅ Schema migrations applied")
    except Exception as e:  # noqa: BLE001 - startup must not be fatal here
        print(f"⚠️  Schema migration step skipped: {e}")
