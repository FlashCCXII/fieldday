#!/usr/bin/env python3
"""
Seed soccer fixtures, results and club colours (EPL, La Liga, Bundesliga,
Serie A, Ligue 1, Champions League; World Cup / Euros in their years) from
football-data.org.

  python database/soccer_seeder.py            this season, every competition (daily)
  python database/soccer_seeder.py --full     last season and this one
  python database/soccer_seeder.py --only epl,ucl

One request per competition-season (all its matches), so a full run is ~14
requests - well inside the free tier's 10/minute with the client's pacing.
"""
import argparse
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import clock  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from gamelines import soccer_source as src  # noqa: E402
from gamelines.store import Cache  # noqa: E402


def current_season(today: date = None) -> int:
    today = today or date.today()
    return today.year if today.month >= 7 else today.year - 1


def seed_competition(db, client, league: str, season: int, log=print) -> int:
    code = src.COMPETITIONS[league]
    data = client.get(f"/v4/competitions/{code}/matches", season=season)
    if not data:
        log(f"  {league} {season}: not available on this plan / season - skipped")
        return 0
    cache = Cache(db, league)
    n = 0
    for m in data.get("matches") or []:
        ht, at = m.get("homeTeam") or {}, m.get("awayTeam") or {}
        if not ht.get("id") or not at.get("id"):
            continue                                  # knockout slot not decided yet
        home = cache.team(ht["id"], name=ht.get("shortName") or ht.get("name"), abbr=ht.get("tla"),
                          logo_url=ht.get("crest"))
        away = cache.team(at["id"], name=at.get("shortName") or at.get("name"), abbr=at.get("tla"),
                          logo_url=at.get("crest"))
        start = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00")) if m.get("utcDate") else None
        final = m.get("status") in ("FINISHED", "AWARDED")
        h, a, h90, a90, decided = src.scores(m) if final else (None, None, None, None, None)
        cache.game(m["id"], season=season, week=m.get("matchday"),
                   season_type="postseason" if m.get("stage") not in (None, "REGULAR_SEASON", "LEAGUE_STAGE", "GROUP_STAGE") else "regular",
                   start_time=start, game_date=clock.et_date(start) if start else date.today(),
                   neutral_site=m.get("stage") in src.NEUTRAL_STAGES,
                   home_team_id=home.id, away_team_id=away.id,
                   home_score=h, away_score=a, home_score_reg=h90, away_score_reg=a90,
                   decided_in=decided, completed=final, extra={"stage": m.get("stage")})
        n += 1
    db.commit()
    log(f"  {league} {season}: {n} matches")
    return n


def seed_colors(db, client, league: str, season: int, log=print) -> int:
    """Club colours from the competition's team list (one request)."""
    data = client.get(f"/v4/competitions/{src.COMPETITIONS[league]}/teams", season=season)
    if not data:
        return 0
    cache = Cache(db, league)
    n = 0
    for t in data.get("teams") or []:
        primary, secondary = src.club_colors(t.get("id"), t.get("clubColors"))
        if t.get("id") is None or primary is None:
            continue
        cache.team(t["id"], name=t.get("shortName") or t.get("name"), abbr=t.get("tla"),
                   logo_url=t.get("crest"), color=primary, alt_color=secondary)
        n += 1
    db.commit()
    log(f"  {league} {season}: colours for {n} clubs")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--only", default="")
    args = ap.parse_args(argv)
    run_migrations(engine)
    client, db = src.FootballDataClient(), SessionLocal()
    now = current_season()
    leagues = [x for x in (args.only.split(",") if args.only else src.COMPETITIONS)]
    seasons = [now - 1, now] if args.full else [now]
    try:
        for lg in leagues:
            for s in seasons:
                # World Cup / Euros are named by calendar year and only exist
                # in their years; a missing one comes back empty and is skipped.
                if lg in ("worldcup", "euro"):
                    s = date.today().year + (s - now)
                seed_competition(db, client, lg, s)
            if lg not in ("worldcup", "euro"):
                seed_colors(db, client, lg, now)
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
