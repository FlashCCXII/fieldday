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

import re
from typing import Optional

from sqlalchemy import text


# (table, column, type) - applied as ALTER TABLE ... ADD COLUMN IF NOT EXISTS.
ADDITIVE_COLUMNS = [
    ("bets", "basketball_game_id", "INTEGER"),
    ("bets", "nfl_game_id", "INTEGER"),
    ("bets", "actual_value", "DOUBLE PRECISION"),
    ("bets", "settled_at", "TIMESTAMP WITH TIME ZONE"),
    ("bets", "settled_by", "VARCHAR"),
    # Which convention `line` is in. Deliberately left NULL on existing rows:
    # NULL means "placed before the two sports agreed on a spread sign", and
    # the resolver refuses to auto-settle those. See Bet.line_basis.
    ("bets", "line_basis", "VARCHAR"),
    # The model's view at placement (see Bet.model_projection). Existing rows
    # stay NULL: there is no honest way to reconstruct what an older model
    # said, and a backfilled value would look like a snapshot while not being
    # one.
    ("bets", "game_link_source", "VARCHAR"),
    ("bets", "model_projection", "DOUBLE PRECISION"),
    ("bets", "model_sd", "DOUBLE PRECISION"),
    ("bets", "model_p_hit", "DOUBLE PRECISION"),
    ("bets", "model_recent_avg", "DOUBLE PRECISION"),
    ("bets", "model_version", "VARCHAR"),
    # League-generic references (core/models.py, docs/EXPANSION-2026-09.md).
    ("bets", "league", "VARCHAR"),
    ("bets", "game_ref", "VARCHAR"),
    ("bets", "subject_kind", "VARCHAR"),
    ("bets", "subject_ref", "VARCHAR"),
    ("bets", "slip_id", "VARCHAR"),
    ("bets", "market_line", "DOUBLE PRECISION"),
    ("bets", "market_book", "VARCHAR"),
    ("bets", "placed_book", "VARCHAR"),
    ("bets", "deleted_at", "TIMESTAMP WITH TIME ZONE"),
    ("league_games", "decided_in", "VARCHAR"),
    ("league_games", "home_score_reg", "INTEGER"),
    ("league_games", "away_score_reg", "INTEGER"),
    ("league_games", "extra", "JSON"),
    ("users", "username", "VARCHAR"),
    ("users", "visibility", "VARCHAR DEFAULT 'private'"),
    ("users", "avatar", "BYTEA"),
    ("users", "avatar_type", "VARCHAR"),
    ("users", "avatar_version", "INTEGER DEFAULT 0"),
    ("users", "age_confirmed_at", "TIMESTAMP WITH TIME ZONE"),
    ("users", "settings", "JSON"),
    ("projection_snapshots", "top_pick", "BOOLEAN DEFAULT FALSE"),
    # Game environment from the nflverse schedule. Added here as well as in the
    # models so the API boots against a database seeded before they existed -
    # otherwise every game query fails with UndefinedColumn until a reseed.
    # They arrive EMPTY; only a reseed fills them.
    ("nfl_games", "spread_line", "DOUBLE PRECISION"),
    ("nfl_games", "total_line", "DOUBLE PRECISION"),
    ("nfl_games", "home_moneyline", "INTEGER"),
    ("nfl_games", "away_moneyline", "INTEGER"),
    ("nfl_games", "roof", "VARCHAR"),
    ("nfl_games", "surface", "VARCHAR"),
    ("nfl_games", "temp", "DOUBLE PRECISION"),
    ("nfl_games", "wind", "DOUBLE PRECISION"),
    ("nfl_games", "location", "VARCHAR"),
    ("nfl_games", "forecast_wind", "DOUBLE PRECISION"),
    ("nfl_games", "forecast_precip", "INTEGER"),
    ("nfl_games", "forecast_summary", "VARCHAR"),
    ("nfl_games", "forecast_at", "TIMESTAMP WITH TIME ZONE"),
    ("nfl_games", "home_rest", "INTEGER"),
    ("nfl_games", "away_rest", "INTEGER"),
    # Branding (core/branding.py) and kickoff time.
    ("nfl_teams", "team_color", "VARCHAR"),
    ("nfl_teams", "team_color2", "VARCHAR"),
    ("nfl_teams", "team_logo_wikipedia", "VARCHAR"),
    ("nfl_teams", "team_logo_espn", "VARCHAR"),
    ("nfl_players", "headshot_url", "VARCHAR"),
    ("nfl_players", "roster_season", "INTEGER"),
    ("nfl_players", "roster_status", "VARCHAR"),
    ("nfl_games", "kickoff_time", "VARCHAR"),
    ("basketball_teams", "color", "VARCHAR"),
    ("basketball_games", "start_time", "TIMESTAMP WITH TIME ZONE"),
    ("basketball_games", "spread_line", "DOUBLE PRECISION"),
    ("basketball_games", "total_line", "DOUBLE PRECISION"),
    ("basketball_games", "lines_updated_at", "TIMESTAMP WITH TIME ZONE"),
    ("basketball_games", "season_type", "INTEGER"),
    ("basketball_teams", "alternate_color", "VARCHAR"),
    ("basketball_teams", "logo_url", "VARCHAR"),
    ("basketball_players", "team_id", "INTEGER"),
    ("basketball_players", "position", "VARCHAR"),
    ("basketball_players", "roster_updated_at", "TIMESTAMP WITH TIME ZONE"),
    # Kicking and target markets. Added here as well as in the seeder so the
    # API can boot against a database seeded before they existed - otherwise
    # every player query fails with UndefinedColumn until a reseed runs.
    ("nfl_player_game_stats", "targets", "INTEGER"),
    ("nfl_player_game_stats", "field_goals_made", "INTEGER"),
    ("nfl_player_game_stats", "field_goals_attempted", "INTEGER"),
    ("nfl_player_game_stats", "extra_points_made", "INTEGER"),
    ("nfl_player_game_stats", "extra_points_attempted", "INTEGER"),
]

# Natural-key uniqueness for the stats tables.
#
# Both have a surrogate autoincrement `id`, so nothing stopped the same
# (player, game) pair being inserted twice - which was invisible while every
# seed truncated first. Incremental seeding needs these: ON CONFLICT requires a
# unique constraint to conflict against, and without one Postgres raises
# "no unique or exclusion constraint matching the ON CONFLICT specification".
#
# A unique INDEX rather than a table constraint, because CREATE UNIQUE INDEX
# supports IF NOT EXISTS and ADD CONSTRAINT does not.
UNIQUE_INDEXES = [
    # One designation per player-week. The feed carries several updates for
    # the same player-week as the week progresses, and the seeder keeps the
    # last; this is what lets it upsert rather than accumulate duplicates.
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_nfl_injuries "
    "ON nfl_injuries (player_id, season, week)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_nfl_player_game_stats "
    "ON nfl_player_game_stats (player_id, game_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_nfl_team_game_stats "
    "ON nfl_team_game_stats (team_id, game_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_basketball_player_game_stats "
    "ON basketball_player_game_stats (player_id, game_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_basketball_team_game_stats "
    "ON basketball_team_game_stats (team_id, game_id)",
]

INDEXES = [
    # The lookup every projection does: this player, this week.
    "CREATE INDEX IF NOT EXISTS ix_nfl_injuries_lookup "
    "ON nfl_injuries (season, week, player_id)",
    "CREATE INDEX IF NOT EXISTS ix_bets_user_status ON bets (user_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_seed_runs_started ON seed_runs (started_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_bets_basketball_game_id ON bets (basketball_game_id)",
    "CREATE INDEX IF NOT EXISTS ix_bets_nfl_game_id ON bets (nfl_game_id)",
    "CREATE INDEX IF NOT EXISTS ix_bets_slip_id ON bets (slip_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_username ON users (username)",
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


# One-off data backfills. Idempotent (every one is guarded by IS NULL), so
# running them on every boot costs a no-op UPDATE once they've applied.
#
# Existing bets predate the league-generic references in core/models.py. New
# writes fill them via a before_insert/before_update hook, but that only fires
# on rows being written - old rows need this. Plain SQL that works on both
# Postgres (where `sport` is an enum compared to a text literal) and SQLite.
BACKFILLS = [
    "UPDATE bets SET league = CASE WHEN sport = 'FOOTBALL' THEN 'nfl' "
    "WHEN sport = 'BASKETBALL' THEN 'nba' END WHERE league IS NULL",
    "UPDATE bets SET game_ref = CAST(nfl_game_id AS VARCHAR) "
    "WHERE league = 'nfl' AND game_ref IS NULL AND nfl_game_id IS NOT NULL",
    "UPDATE bets SET game_ref = CAST(basketball_game_id AS VARCHAR) "
    "WHERE league = 'nba' AND game_ref IS NULL AND basketball_game_id IS NOT NULL",
    "UPDATE bets SET subject_kind = 'player', subject_ref = nfl_player_id "
    "WHERE league = 'nfl' AND subject_ref IS NULL AND nfl_player_id IS NOT NULL",
    "UPDATE bets SET subject_kind = 'team', subject_ref = CAST(nfl_team_id AS VARCHAR) "
    "WHERE league = 'nfl' AND subject_ref IS NULL AND nfl_team_id IS NOT NULL",
    "UPDATE bets SET subject_kind = 'player', subject_ref = CAST(basketball_player_id AS VARCHAR) "
    "WHERE league = 'nba' AND subject_ref IS NULL AND basketball_player_id IS NOT NULL",
    "UPDATE bets SET subject_kind = 'team', subject_ref = CAST(basketball_team_id AS VARCHAR) "
    "WHERE league = 'nba' AND subject_ref IS NULL AND basketball_team_id IS NOT NULL",
]


# What the database already has, read from the catalog (Dec 2026). Even "ADD COLUMN IF NOT EXISTS"
# and "CREATE INDEX IF NOT EXISTS" take a table lock before finding there's nothing to do, so two
# processes starting together - the two Projection snapshots jobs, an odds refresh during a Data
# refresh - queued on each other's no-ops for the 5 s lock_timeout, statement after statement:
# about a minute per start, and logs full of LockNotAvailable. Statements already applied are now
# skipped; catalog reads take no table locks.
_INDEX_NAME = re.compile(r"CREATE (?:UNIQUE )?INDEX IF NOT EXISTS (\w+)", re.IGNORECASE)
_LEAGUE_GAME_INDEX = "CREATE INDEX IF NOT EXISTS ix_bets_league_game ON bets (league, game_ref)"


def _catalog(conn) -> Optional[dict]:
    """Postgres: the columns, indexes, constraints and enum values already there. None elsewhere."""
    if conn.dialect.name != "postgresql":
        return None
    rows = lambda sql: conn.execute(text(sql)).all()  # noqa: E731
    return {
        "columns": {(t, c) for t, c in rows("SELECT table_name, column_name FROM information_schema.columns "
                                            "WHERE table_schema = current_schema()")},
        "indexes": {n for (n,) in rows("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")},
        "constraints": {n for (n,) in rows("SELECT c.conname FROM pg_constraint c JOIN pg_namespace n "
                                           "ON n.oid = c.connamespace WHERE n.nspname = current_schema()")},
        "enum_values": {(t, v) for t, v in rows("SELECT t.typname, e.enumlabel FROM pg_enum e "
                                                "JOIN pg_type t ON t.oid = e.enumtypid")},
    }


def pending(have: Optional[dict]):
    """(statements, unique-index statements) that would change something; all of them when `have` is None."""
    def index_needed(statement):
        m = _INDEX_NAME.search(statement)
        return have is None or m is None or m.group(1) not in have["indexes"]

    statements = [
        *(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c} {ct}"
          for t, c, ct in ADDITIVE_COLUMNS if have is None or (t, c) not in have["columns"]),
        *(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS {c}"
          for t, c in DROP_CONSTRAINTS if have is None or c in have["constraints"]),
        *(s for s in INDEXES if index_needed(s)),
        # IF NOT EXISTS on ADD VALUE needs Postgres 12+; both Render
        # and the local docker-compose image are well past that.
        *(f"ALTER TYPE {t} ADD VALUE IF NOT EXISTS '{v}'"
          for t, v in ENUM_VALUES if have is None or (t, v) not in have["enum_values"]),
        *([_LEAGUE_GAME_INDEX] if index_needed(_LEAGUE_GAME_INDEX) else []),
        # After the columns exist, which the ALTERs above guarantee. Row-level, and a no-op once applied.
        *BACKFILLS,
    ]
    return statements, [s for s in UNIQUE_INDEXES if index_needed(s)]


def run_migrations(engine) -> None:
    """
    Apply additive schema fixes. Never raises - a failure here should surface as
    a warning rather than stopping the app from booting, because the most likely
    cause is a database that is briefly unreachable, not a broken schema.
    """
    _create_new_tables(engine)
    # PER-STATEMENT error handling, not one try around the lot.
    #
    # With a single wrapper, the FIRST failure aborted everything after it. A
    # seeder run against a database with no `bets` table would fail on the
    # first ALTER and silently skip every nfl_games column behind it - and the
    # symptom lands far away, as `column "spread_line" does not exist` during
    # an insert, long after the step that was supposed to add it "succeeded".
    #
    # Each statement is independent and guarded by IF NOT EXISTS, so there is
    # no reason for one to stop the next.
    failures = []
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            if engine.dialect.name == "postgresql":
                # Never wait forever for a lock. Even "ADD COLUMN IF NOT
                # EXISTS" needs an exclusive lock on the table, so ANY open
                # read on it - a long backtest or seed against the same
                # database - made boot hang until Render gave up on the port
                # (Oct 2026). A statement that can't get its lock in 5s is
                # skipped and retried on the next boot/run.
                conn.execute(text("SET lock_timeout = '5s'"))
            try:
                have = _catalog(conn)
            except Exception:  # noqa: BLE001 - can't read the catalog: try everything, as before
                have = None
            statements, unique_indexes = pending(have)
            for statement in statements:
                try:
                    conn.execute(text(statement))
                except Exception as exc:  # noqa: BLE001
                    failures.append((statement, exc))

            # Separated because this one has a specific, actionable cause: a
            # database carrying duplicates from before the constraint existed.
            for statement in unique_indexes:
                try:
                    conn.execute(text(statement))
                except Exception as e:
                    print(f"⚠️  Could not create a unique index: {e}")
                    print("    There are probably duplicate (player, game) rows "
                          "from before this constraint existed.")
                    print("    A full reseed (--full) clears them.")
    except Exception as e:  # noqa: BLE001 - startup must not be fatal here
        print(f"⚠️  Schema migration step skipped entirely: {e}")
        return

    if failures:
        # Named individually. A count alone would not have told me which
        # column was missing when the insert failed three hundred lines later.
        print(f"⚠️  {len(failures)} schema statement(s) failed:")
        for statement, exc in failures[:10]:
            print(f"    {statement}")
            print(f"      -> {type(exc).__name__}: {exc}")
    else:
        print("✅ Schema migrations applied")


def _create_new_tables(engine) -> None:
    """
    Whole tables added after the original schema, created if missing.

    The API creates every table on boot, but the backtest and the seeders
    call only run_migrations - so a table added since a database was last
    booted against (nfl_depth_overrides, Oct 2026) didn't exist there and the
    first query on it failed the whole backtest. CREATE IF NOT EXISTS, so
    harmless everywhere else.
    """
    try:
        from sqlalchemy import text as _text
        from database.base import Base
        from core.models import Follow
        from football.models import NFLDepthOverride
        from odds.models import PropLine
        from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam
        from history.models import ProjectionSnapshot
        from hub.cache import HubCache
        from billing.models import AuditLog, EntitlementGrant, Subscription
        from hub.play_of_day import PlayOfDay
        from playbook.routes import PlaybookRun
        from availability.models import PlayerAvailability
        Base.metadata.create_all(bind=engine, tables=[
            PlayerAvailability.__table__, PlayOfDay.__table__, PlaybookRun.__table__,
            Subscription.__table__, EntitlementGrant.__table__, AuditLog.__table__,
            ProjectionSnapshot.__table__, HubCache.__table__,
            NFLDepthOverride.__table__, Follow.__table__, PropLine.__table__,
            LeagueTeam.__table__, LeagueGame.__table__,
            LeaguePlayer.__table__, LeaguePlayerGameStat.__table__,
        ])
    except Exception as exc:  # noqa: BLE001 - never stop a boot or a run over this
        print(f"  (could not create new tables: {type(exc).__name__}: {exc})")


def create_new_tables(engine) -> None:
    """Public name for jobs that run outside the web app (availability.refresh)."""
    _create_new_tables(engine)
