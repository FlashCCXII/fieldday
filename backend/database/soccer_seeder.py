#!/usr/bin/env python3
"""
Seed soccer fixtures, results and club colours (EPL, La Liga, Bundesliga,
Serie A, Ligue 1, Champions League; World Cup / Euros in their years) from
football-data.org.

  python database/soccer_seeder.py            this season, every competition (daily)
  python database/soccer_seeder.py --full     last season and this one
  python database/soccer_seeder.py --only epl,ucl
  python database/soccer_seeder.py --players-since 2026-08-01 --budget-min 60   player stats backfill

Player match stats come from ESPN (gamelines/espn_soccer.py), ~35 calls a
match: the daily run takes the last 5 days' matches; --full backfills the
season, resumably.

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


def seed_player_stats(db, espn, league: str, since: date, budget_s: float = 1800.0, log=print,
                      now=None) -> dict:
    """
    Player match stats from ESPN (gamelines/espn_soccer.py) for finished
    fixtures since `since` that have none yet. Resumable: a match is stored
    whole or not at all, and the run stops at the time budget.

    Loaded rows are kept fresh across the per-match commits (1 Dec 2026): by
    default a commit expires every object, and the next match then re-reads
    each player, team and fixture it touches, a round trip each. This run is
    the only writer to them, so nothing goes stale.
    """
    keep = db.expire_on_commit
    db.expire_on_commit = False
    try:
        return _seed_player_stats(db, espn, league, since, budget_s, log)
    finally:
        db.expire_on_commit = keep


def _seed_player_stats(db, espn, league, since, budget_s, log) -> dict:
    import time as _time
    from gamelines import espn_soccer as es
    from gamelines.models import LeagueGame, LeaguePlayerGameStat, LeagueTeam
    if league not in es.SLUGS:
        return {"matches": 0, "player_games": 0, "unmatched": 0}
    start = _time.time()
    have = {gid for (gid,) in db.query(LeaguePlayerGameStat.game_id).filter(LeaguePlayerGameStat.league == league).distinct()}
    games = (db.query(LeagueGame).filter(LeagueGame.league == league, LeagueGame.completed.is_(True),
                                         LeagueGame.home_score.isnot(None), LeagueGame.game_date >= since)
             .order_by(LeagueGame.game_date).all())
    games = [g for g in games if g.id not in have]
    teams = {t.id: t for t in db.query(LeagueTeam).filter(LeagueTeam.league == league)}
    # One player across competitions (gamelines/soccer_identity.py): players live
    # under "soccer"; each match row keeps its competition.
    from gamelines.soccer_identity import SHARED
    cache, people = Cache(db, league), Cache(db, SHARED)
    boards, matches, stored, unmatched = {}, 0, 0, 0
    for g in games:
        if _time.time() - start > budget_s:
            log(f"  {league}: time budget reached, {len(games) - matches - unmatched} matches left for the next run")
            break
        events = []
        for day in es.days_to_check(g):
            if day not in boards:
                boards[day] = es.parse_events(espn.scoreboard(league, day))
            events += boards[day]
        ev = es.match_event(g, teams.get(g.home_team_id), teams.get(g.away_team_id), events)
        if ev is None:
            unmatched += 1
            continue
        rows = []
        for side, team_id in (("home", g.home_team_id), ("away", g.away_team_id)):
            for e in es.parse_roster(espn.roster(league, ev["id"], ev[side]["id"])):
                st = es.parse_stats(espn.get(e["stats_ref"])) if e["stats_ref"] else {}
                if not st.get("minutes"):
                    continue                          # an unused sub
                rows.append((e, team_id, st))
        stat_rows = []
        for e, team_id, st in rows:
            known = people.players.get(str(e["id"]))
            info = {}
            if known is None or not known.position:
                info = es.parse_athlete(espn.get(e["athlete_ref"])) if e["athlete_ref"] else {}
            # Positions come from ESPN's player profile (its roster data), not from usage.
            player = people.player(e["id"], name=info.get("name") or (known.name if known else str(e["id"])),
                                   team_id=team_id, position=info.get("position"))
            stat_rows.append({"league": league, "game_id": g.id, "player_id": player.id, "team_id": team_id,
                              "usage": st.get("minutes"), "starter": e["starter"], "stats": st})
        if stat_rows:
            # A match with no stats yet: one multi-row insert, not a round trip per player.
            from sqlalchemy import insert
            db.execute(insert(LeaguePlayerGameStat), stat_rows)
        stored += len(stat_rows)
        g.extra = {**(g.extra or {}), "espn_event": ev["id"]}
        db.commit()
        matches += 1
    log(f"  {league}: player stats for {matches} match(es), {stored} player-games"
        + (f", {unmatched} not found on ESPN" if unmatched else ""))
    return {"matches": matches, "player_games": stored, "unmatched": unmatched}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--no-players", action="store_true", help="fixtures only, no ESPN player stats")
    ap.add_argument("--players-days", type=int, default=5,
                    help="player stats for matches in the last N days (the daily run)")
    ap.add_argument("--players-since", default="", help="YYYY-MM-DD: backfill player stats from this date")
    ap.add_argument("--budget-min", type=float, default=30.0,
                    help="stop player stats after this many minutes (the daily run needs ~3)")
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
        if not args.no_players:
            from datetime import timedelta
            from gamelines import espn_soccer
            espn = espn_soccer.ESPNClient()
            # --full (a manual "full" Data refresh) backfills the season so far;
            # resumable, so repeat runs finish a backfill the budget cut short.
            since = (date.fromisoformat(args.players_since) if args.players_since
                     else date(now, 7, 1) if args.full
                     else date.today() - timedelta(days=args.players_days))
            budget = args.budget_min * 60
            t0 = __import__("time").time()
            for lg in leagues:
                left = budget - (__import__("time").time() - t0)
                if left <= 0:
                    break
                seed_player_stats(db, espn, lg, since, budget_s=left)
            print(f"ESPN calls this run: {espn.calls}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
