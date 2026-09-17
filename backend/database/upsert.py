# backend/database/upsert.py
#
# INSERT ... ON CONFLICT DO UPDATE for a DataFrame.
#
# pandas' to_sql has no upsert. `if_exists='append'` duplicates every row that
# already exists, and `'replace'` drops the table (taking its indexes, foreign
# keys and constraints with it). That gap is why both seeders were written as
# TRUNCATE-then-reload, which is:
#
#   * slow - hundreds of MB re-downloaded to rewrite rows that didn't change;
#   * memory-hungry - every season parsed at once, which is what OOM-killed the
#     Render instance on 15 September;
#   * DESTRUCTIVE ON FAILURE - the truncate lands first, so a crash halfway
#     leaves an empty database rather than a slightly stale one.
#
# The last point is the one that actually hurt. An upsert has no such window:
# rows are replaced in place, and a failure leaves the previous data intact.
#
# This was only possible once ids became deterministic. While nfl_games.id was
# assigned by arrival order the same game got a different id on every run, so
# there was no key to conflict ON.

import pandas as pd
from sqlalchemy import MetaData, Table


def _dialect_insert(engine):
    """ON CONFLICT is Postgres and SQLite (3.24+); the tests use SQLite."""
    name = engine.dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise NotImplementedError(
            f"upsert is not implemented for the {name!r} dialect"
        )
    return insert


def upsert_dataframe(engine, table_name, df, conflict_columns,
                     update_columns=None, chunksize=2000):
    """
    Insert `df` into `table_name`, updating rows that already exist.

    `conflict_columns` must be covered by a primary key or unique constraint -
    otherwise Postgres raises "no unique or exclusion constraint matching the
    ON CONFLICT specification". See database/schema_migrations.py, which
    creates the natural-key constraints the stats tables need.

    `update_columns` defaults to every column except the conflict key. Pass a
    narrower list to leave columns alone on update.

    Returns the number of rows sent. Chunked so a season's stats don't become
    one enormous statement - that was half the memory problem.
    """
    if df is None or df.empty:
        return 0

    insert = _dialect_insert(engine)
    table = Table(table_name, MetaData(), autoload_with=engine)

    columns = [c for c in df.columns if c in table.columns]
    missing = set(df.columns) - set(columns)
    if missing:
        # Silently dropping a column is how a stat becomes all-NULL without
        # anyone noticing, so say it out loud.
        print(f"  (ignoring columns not in {table_name}: {sorted(missing)})")

    if update_columns is None:
        update_columns = [c for c in columns if c not in conflict_columns]

    # De-duplicate on the conflict key BEFORE sending.
    #
    # Postgres refuses an INSERT whose own VALUES list contains the same
    # conflict key twice:
    #
    #   ON CONFLICT DO UPDATE command cannot affect row a second time
    #
    # It has no way to decide which of the two should win. `to_sql(append)`
    # never hit this because it simply inserted both - which is exactly the
    # duplicate-row problem the unique indexes now prevent. Keeping the LAST
    # occurrence matches the feeds' own convention of appending corrections.
    missing_keys = [c for c in conflict_columns if c not in df.columns]
    if missing_keys:
        raise KeyError(
            f"{table_name}: conflict columns {missing_keys} are not in the frame"
        )
    before = len(df)
    df = df.drop_duplicates(subset=conflict_columns, keep="last")
    if len(df) < before:
        print(f"  ({table_name}: dropped {before - len(df)} duplicate "
              f"{'/'.join(conflict_columns)} rows before upserting)")

    # NaN -> None, and it has to go through object dtype to stick.
    #
    # `df.where(pd.notnull(df), None)` LOOKS like it does this and does not. A
    # float64 column cannot hold None, so pandas converts it straight back to
    # NaN and the frame comes out unchanged. psycopg2 then adapts that NaN to
    # 'NaN'::float, and Postgres refuses to coerce NaN into an integer column:
    #
    #   psycopg2.errors.NumericValueOutOfRange: integer out of range
    #
    # which is a thoroughly misleading way to say "this value is not a number".
    # Unplayed fixtures carry NaN scores, so every incremental refresh of a
    # season in progress hit it. SQLite stores NaN without complaint, which is
    # why the tests missed it.
    #
    # Casting to object first gives the column somewhere to put None. notna()
    # covers NaT and pd.NA as well.
    subset = df[columns]
    frame = subset.astype(object).where(subset.notna(), None)
    total = 0

    with engine.begin() as conn:
        for start in range(0, len(frame), chunksize):
            rows = frame.iloc[start:start + chunksize].to_dict(orient="records")
            if not rows:
                continue
            statement = insert(table).values(rows)
            if update_columns:
                statement = statement.on_conflict_do_update(
                    index_elements=conflict_columns,
                    set_={c: statement.excluded[c] for c in update_columns},
                )
            else:
                # Nothing to update - the row is its own key (a team, a player
                # with only an id). Leaving it alone is correct.
                statement = statement.on_conflict_do_nothing(
                    index_elements=conflict_columns
                )
            conn.execute(statement)
            total += len(rows)

    return total
