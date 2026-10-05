"""
Hand-set NFL depth ranks, for when the usage heuristic gets a starter wrong.

    python database/depth_override.py list [MIA]
    python database/depth_override.py set MIA "Malik Willis" 1 --note "named starter wk5"
    python database/depth_override.py clear MIA "Malik Willis"

`set` takes a team and a player name (or gsis id) and the rank within his
position group (1 = starter). Overrides beat usage on the matchup roster and
in Top Picks' role filter until cleared. Remove them once the box scores
catch up - they don't expire on their own.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from football.models import NFLDepthOverride, NFLPlayer  # noqa: E402


def find_player(db, team, who):
    q = db.query(NFLPlayer).filter(NFLPlayer.team_abbr == team)
    hits = q.filter(NFLPlayer.id == who).all() or q.filter(NFLPlayer.display_name.ilike(who)).all()
    if len(hits) != 1:
        raise SystemExit(f"{len(hits)} players on {team} match {who!r} - use the exact name or gsis id.")
    return hits[0]


def main(argv=None, session_factory=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list"); ls.add_argument("team", nargs="?")
    st = sub.add_parser("set"); st.add_argument("team"); st.add_argument("player"); st.add_argument("rank", type=int)
    st.add_argument("--note")
    cl = sub.add_parser("clear"); cl.add_argument("team"); cl.add_argument("player")
    args = ap.parse_args(argv)
    if session_factory is None:
        from database.db_updater import SessionLocal as session_factory, engine
        from database.base import Base
        Base.metadata.create_all(bind=engine, tables=[NFLDepthOverride.__table__])
    db = session_factory()
    try:
        if args.cmd == "list":
            q = db.query(NFLDepthOverride)
            if args.team:
                q = q.filter(NFLDepthOverride.team_abbr == args.team.upper())
            names = {p.id: p.display_name for p in db.query(NFLPlayer.id, NFLPlayer.display_name)}
            for o in q.order_by(NFLDepthOverride.team_abbr, NFLDepthOverride.rank):
                print(f"{o.team_abbr:<4} #{o.rank}  {names.get(o.player_id, o.player_id)}  {o.note or ''}")
            return 0
        team = args.team.upper()
        p = find_player(db, team, args.player)
        o = db.query(NFLDepthOverride).filter_by(team_abbr=team, player_id=p.id).one_or_none()
        if args.cmd == "set":
            if o is None:
                o = NFLDepthOverride(team_abbr=team, player_id=p.id, rank=args.rank)
                db.add(o)
            o.rank, o.note = args.rank, args.note
            print(f"{team}: {p.display_name} pinned at #{args.rank} ({p.position}).")
        elif o is not None:
            db.delete(o)
            print(f"{team}: override for {p.display_name} cleared.")
        db.commit()
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
