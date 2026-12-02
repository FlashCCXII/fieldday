"""database/schema_migrations.pending: statements already applied are skipped (no table locks for no-ops)."""
import os
import sys

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine  # noqa: E402

from database import schema_migrations as sm  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


every, uniques = sm.pending(None)
check("no catalog (SQLite, or the read failed): everything is tried, as before",
      (len(every), len(uniques)),
      (len(sm.ADDITIVE_COLUMNS) + len(sm.DROP_CONSTRAINTS) + len(sm.INDEXES) + len(sm.ENUM_VALUES) + 1 + len(sm.BACKFILLS),
       len(sm.UNIQUE_INDEXES)))

names = lambda stmts: [sm._INDEX_NAME.search(s).group(1) for s in stmts]  # noqa: E731
done = {"columns": {(t, c) for t, c, _ in sm.ADDITIVE_COLUMNS},
        "indexes": set(names(sm.INDEXES)) | set(names(sm.UNIQUE_INDEXES)) | {"ix_bets_league_game"},
        "constraints": set(), "enum_values": set(sm.ENUM_VALUES)}
stmts, uq = sm.pending(done)
check("an up-to-date database: only the row-level backfills run", (stmts, uq), (list(sm.BACKFILLS), []))

t, c, ct = sm.ADDITIVE_COLUMNS[3]
missing = {**done, "columns": done["columns"] - {(t, c)}}
check("one missing column: just its ALTER (plus backfills)", sm.pending(missing)[0][:-len(sm.BACKFILLS)],
      [f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c} {ct}"])
tbl, con = sm.DROP_CONSTRAINTS[0]
check("a constraint still there gets dropped; absent ones aren't touched",
      sm.pending({**done, "constraints": {con}})[0][:-len(sm.BACKFILLS)], [f"ALTER TABLE {tbl} DROP CONSTRAINT IF EXISTS {con}"])
check("a missing unique index is created", len(sm.pending({**done, "indexes": done["indexes"] - {names(sm.UNIQUE_INDEXES)[0]}})[1]), 1)

eng = create_engine("sqlite://")
with eng.connect() as conn:
    check("SQLite has no catalog read (tries everything)", sm._catalog(conn), None)
sm.run_migrations(eng)            # never raises
check("run_migrations still never raises", True, True)
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
