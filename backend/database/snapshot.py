"""
A copy of the STATS data in one SQLite file, so studies and backtests can run
anywhere (including Claude's sandbox) without the production database.

    python -m database.snapshot --out ../snapshot/fieldday.sqlite        # from DATABASE_URL
    python -m database.snapshot --out x.sqlite --source sqlite:///other.db

Only tables on the INCLUDE list are copied. Users, bets, follows,
subscriptions, entitlements, playbook runs and the audit log never leave the
database, and neither do connection strings. Every table in the app must be on
one of the two lists - tests/test_snapshot.py fails on a new table nobody
classified, so a new user-data table can't slip in by default.

hub_cache: only the frozen model sets and one-time markers ("frozen:%",
"marker:%"), not cached pages.

projection_snapshots: the shadow tests (NFL tiered, NBA calibrated) are BLIND
until they're judged (docs/ABSENCE-ANALYSIS-PLAN.md), so the candidate's
projection ("on", "factor") is stripped from every shadow record. Slice membership and the normal projection
stay, so counts and power can still be checked.

The analysis code runs on SQLite as-is (the tests do):
    DATABASE_URL=sqlite:////abs/path/fieldday.sqlite python analysis/nba_rate_study.py
"""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

INCLUDE = (
    # NBA
    "basketball_teams", "basketball_players", "basketball_games", "basketball_player_game_stats",
    "basketball_team_game_stats",
    # NFL
    "nfl_teams", "nfl_players", "nfl_games", "nfl_player_game_stats", "nfl_team_game_stats", "nfl_injuries",
    "nfl_depth_overrides",
    # WNBA / NHL / MLB / soccer (gamelines)
    "league_teams", "league_players", "league_games", "league_player_game_stats",
    # shared
    "player_availability", "projection_snapshots", "prop_lines", "play_of_day", "seed_runs", "hub_cache",
)
EXCLUDE = ("users", "bets", "follows", "subscriptions", "entitlement_grants", "playbook_runs", "audit_log")
HUB_CACHE_KEYS = ("frozen:%", "marker:%")
SHADOW_HIDDEN = ("on", "factor")       # never leaves the database before the judgement
SHADOW_KEYS = ("shadow_tiered", "shadow_calibrated")   # NFL tiered, NBA calibrated (D2)
META_TABLE = "_snapshot_meta"
BATCH = 5000


def _register_models():
    """Import the modules that define the included tables (not main.py: no app start-up)."""
    import availability.models  # noqa: F401
    import basketball.models  # noqa: F401
    import core.models  # noqa: F401
    import football.models  # noqa: F401
    import gamelines.models  # noqa: F401
    import history.models  # noqa: F401
    import hub.cache  # noqa: F401
    import hub.play_of_day  # noqa: F401
    import odds.models  # noqa: F401
    from database.base import Base
    return Base.metadata


def _target_metadata(source_md, names):
    """Plain copies of the included tables: same columns, primary keys and indexes, no foreign keys
    (a copied table may point at one that isn't copied) and no server defaults (rows are copied whole)."""
    from sqlalchemy import Column, Index, MetaData, Table
    md = MetaData()
    for name in names:
        src = source_md.tables[name]
        t = Table(name, md, *[Column(c.name, c.type, primary_key=c.primary_key, nullable=c.nullable or not c.primary_key,
                                     autoincrement=c.autoincrement) for c in src.columns])
        for idx in src.indexes:
            Index(idx.name, *[t.c[c.name] for c in idx.columns], unique=idx.unique)
    return md


def blind(row: dict) -> dict:
    """A projection_snapshots row with the shadow test's tiered numbers removed."""
    adj = row.get("adjustments")
    if not isinstance(adj, dict):
        return row
    for k in SHADOW_KEYS:
        if isinstance(adj.get(k), dict):
            adj = {**adj, k: {x: v for x, v in adj[k].items() if x not in SHADOW_HIDDEN}}
    return {**row, "adjustments": adj}


def export(source_url: str, out_path: str, skip=(), log=print) -> dict:
    from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, or_, select
    source_md = _register_models()
    names = [n for n in INCLUDE if n not in skip and n in source_md.tables]
    src = create_engine(source_url, pool_pre_ping=True)
    tmp = out_path + ".part"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    if os.path.exists(tmp):
        os.remove(tmp)
    dst = create_engine(f"sqlite:///{os.path.abspath(tmp)}")
    md = _target_metadata(source_md, names)
    md.create_all(dst)
    counts = {}
    with src.connect() as s, dst.begin() as d:
        for name in names:
            t_src, t_dst = source_md.tables[name], md.tables[name]
            q = select(t_src)
            if name == "hub_cache":
                q = q.where(or_(*[t_src.c.key.like(k) for k in HUB_CACHE_KEYS]))
            n = 0
            result = s.execution_options(stream_results=True, yield_per=BATCH).execute(q)
            for chunk in result.partitions(BATCH):
                rows = [dict(r._mapping) for r in chunk]
                if name == "projection_snapshots":
                    rows = [blind(r) for r in rows]
                d.execute(t_dst.insert(), rows)
                n += len(chunk)
            counts[name] = n
            log(f"  {name}: {n:,}")
        meta = Table(META_TABLE, MetaData(), Column("id", Integer, primary_key=True),
                     Column("exported_at", String), Column("tables", Text))
        meta.create(d)
        import json
        d.execute(meta.insert(), [{"id": 1, "exported_at": datetime.now(timezone.utc).isoformat(),
                                   "tables": json.dumps(counts)}])
    src.dispose()
    dst.dispose()
    os.replace(tmp, out_path)
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="SQLite file to write (replaced atomically)")
    ap.add_argument("--source", help="database URL to read (default: DATABASE_URL)")
    ap.add_argument("--skip", action="append", default=[], help="an included table to leave out (repeatable)")
    args = ap.parse_args(argv)
    source = args.source
    if not source:
        from database.db_updater import DATABASE_URL
        source = DATABASE_URL
    print(f"Exporting {len(INCLUDE) - len(args.skip)} stats tables to {args.out}")
    counts = export(source, args.out, skip=set(args.skip))
    size = os.path.getsize(args.out) / 1e6
    print(f"Done: {sum(counts.values()):,} rows, {size:,.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
