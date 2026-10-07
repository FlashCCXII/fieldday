"""
Is a player's injury status reaching the app? Compares what we have stored with
what the nflverse feed says right now.

    python analysis/check_injuries.py Mayfield
    python analysis/check_injuries.py "Baker Mayfield" --feed     # also read the live feed

Prints, for every matching player:
  * his nfl_players row - team, roster_season, roster_status (RES = injured
    reserve, which hides him from rosters entirely)
  * every nfl_injuries row this season (week, game status, practice status)
  * his team's next game and its week - the week the roster reads
  * with --feed: the newest rows for him in nflverse's injuries_<season> file,
    so a gap between the feed and our table is visible at a glance
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import or_  # noqa: E402

from core import clock  # noqa: E402
from database.db_updater import SessionLocal  # noqa: E402
from football.models import NFLGame, NFLInjury, NFLPlayer  # noqa: E402
from football.roster import is_current  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--feed", action="store_true", help="also read the live nflverse injury file")
    args = ap.parse_args()
    db = SessionLocal()
    today = clock.sports_today()
    season = today.year if today.month >= 3 else today.year - 1
    players = db.query(NFLPlayer).filter(NFLPlayer.display_name.ilike(f"%{args.name}%")).all()
    if not players:
        print(f"No player matching '{args.name}'.")
        return

    # The table as a whole: is this season's report arriving at all?
    from sqlalchemy import func
    by_week = (db.query(NFLInjury.week, func.count(NFLInjury.id), func.count(NFLInjury.report_status))
               .filter(NFLInjury.season == season).group_by(NFLInjury.week).order_by(NFLInjury.week).all())
    print(f"Stored {season} injury rows by week (rows / with a game status): "
          + (", ".join(f"wk{w}: {n}/{d}" for w, n, d in by_week) or "NONE"))

    feed = None
    if args.feed:
        import nfl_data_py as nfl
        feed = nfl.import_injuries([season])
        print(f"Feed {season}: {len(feed):,} rows, weeks {sorted(feed['week'].dropna().unique().astype(int).tolist())}")
        print(f"Feed columns: {', '.join(feed.columns)}")
        id_col = next((c for c in ("gsis_id", "player_id") if c in feed.columns), None)
        if id_col is None:
            print("  !! the feed has no gsis_id/player_id column - nothing can be joined to players")
            feed = None
    for p in players:
        print(f"\n{p.display_name} ({p.id})  {p.position}  team={p.team_abbr}  "
              f"roster_season={p.roster_season}  roster_status={p.roster_status}  "
              f"shown on rosters={is_current(p.roster_season, p.roster_status, season)}")
        nxt = (db.query(NFLGame).filter(or_(NFLGame.home_team_abbr == p.team_abbr,
                                            NFLGame.away_team_abbr == p.team_abbr),
                                        NFLGame.game_date >= today)
               .order_by(NFLGame.game_date).first())
        if nxt:
            print(f"  next game: week {nxt.week}, {nxt.game_date}, {nxt.away_team_abbr} @ {nxt.home_team_abbr}")
        rows = (db.query(NFLInjury).filter(NFLInjury.player_id == p.id, NFLInjury.season == season)
                .order_by(NFLInjury.week).all())
        if not rows:
            print(f"  no injury rows stored for {season}")
        for r in rows:
            print(f"  stored  wk {r.week:>2}  status={r.report_status!s:<12} practice={r.practice_status!s:<40} "
                  f"modified={r.date_modified}")
        if feed is not None:
            sort = [c for c in ("week", "date_modified") if c in feed.columns]
            mine = feed[feed[id_col] == p.id].sort_values(sort)
            if mine.empty:
                print("  feed: no rows for him this season")
            for _, r in mine.tail(6).iterrows():
                print(f"  feed    wk {int(r['week']):>2}  status={r.get('report_status')!s:<12} "
                      f"practice={r.get('practice_status')!s:<40} modified={r.get('date_modified')}")
    db.close()


if __name__ == "__main__":
    main()
