#!/usr/bin/env python3
"""
Seed NHL teams, games, player box scores and current rosters from the NHL's
public web API (gamelines/nhl_source.py) into the league-generic tables.

  python database/nhl_seeder.py            this season: new results + the next 2 weeks (daily job)
  python database/nhl_seeder.py --full     last season and this one, every game (and re-reads
                                           box scores stored before the current stat format)
  python database/nhl_seeder.py --season 2024

Resumable: a finished game whose box score is already stored is skipped, so
a long --full run that stops can simply be run again. Upserts on the API's
own ids; never truncates (bets point at our ids).
"""
import argparse
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import clock  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from gamelines import nhl_source as src  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayerGameStat  # noqa: E402
from gamelines.store import Cache  # noqa: E402

LEAGUE = "nhl"
SEASONS_BACK = 1
GAME_TYPES = {2: "regular", 3: "postseason"}      # preseason (1) skipped


def current_season(today: date = None) -> int:
    today = today or date.today()
    return today.year if today.month >= 8 else today.year - 1


def _parse_utc(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def store_schedule_game(cache: Cache, g: dict):
    if g.get("gameType") not in GAME_TYPES:
        return None
    home = cache.team(g["homeTeam"]["id"], **src.team_info(g["homeTeam"]))
    away = cache.team(g["awayTeam"]["id"], **src.team_info(g["awayTeam"]))
    start = _parse_utc(g.get("startTimeUTC"))
    final = g.get("gameState") in src.FINAL_STATES
    return cache.game(
        g["id"], season=src.season_start_year(g["season"]), season_type=GAME_TYPES[g["gameType"]],
        start_time=start, game_date=clock.et_date(start), neutral_site=bool(g.get("neutralSite")),
        home_team_id=home.id, away_team_id=away.id,
        home_score=g["homeTeam"].get("score") if final else None,
        away_score=g["awayTeam"].get("score") if final else None, completed=final)


def store_boxscore(db, cache: Cache, game: LeagueGame, box: dict, pbp: dict = None) -> int:
    counts = src.pbp_counts(pbp or {})
    last = (box.get("gameOutcome") or {}).get("lastPeriodType") or "REG"
    hs, as_ = box["homeTeam"].get("score"), box["awayTeam"].get("score")
    game.home_score, game.away_score, game.completed = hs, as_, True
    game.decided_in = last
    if last in ("OT", "SO") and hs is not None:
        # Level after regulation by definition.
        game.home_score_reg = game.away_score_reg = min(hs, as_)
    else:
        game.home_score_reg = game.away_score_reg = None
    n = 0
    sides = (("homeTeam", game.home_team_id), ("awayTeam", game.away_team_id))
    for side, team_id in sides:
        groups = (box.get("playerByGameStats") or {}).get(side) or {}
        for grp in ("forwards", "defense", "goalies"):
            for p in groups.get(grp) or []:
                toi = src.toi_minutes(p.get("toi"))
                if toi <= 0:
                    continue                         # dressed, didn't play
                player = cache.player(p["playerId"], name=(p.get("name") or {}).get("default") or str(p["playerId"]),
                                      position=p.get("position"))
                if player.team_id is None:
                    player.team_id = team_id
                goalie = grp == "goalies"
                cache.stat(game.id, player.id, team_id=team_id, usage=round(toi, 2),
                           starter=bool(p.get("starter")) if goalie else None,
                           stats=src.goalie_stats(p) if goalie else src.skater_stats(p, counts.get(p["playerId"])))
                n += 1
    return n


def refresh_rosters(db, client, cache: Cache, log=print):
    """Full names, positions, headshots and CURRENT teams for every rostered
    player; anyone on no roster loses last season's team (store.detach_unrostered)."""
    from gamelines.store import detach_unrostered
    rostered, failed = set(), 0
    for abbr, team in [(t.abbr, t) for t in cache.teams.values() if t.abbr]:
        try:
            r = client.get(f"/v1/roster/{abbr}/current")
        except Exception as exc:  # noqa: BLE001 - one team's roster mustn't stop the run
            log(f"  roster {abbr}: {type(exc).__name__}")
            failed += 1
            continue
        for grp in ("forwards", "defensemen", "goalies"):
            for p in r.get(grp) or []:
                name = f"{(p.get('firstName') or {}).get('default', '')} {(p.get('lastName') or {}).get('default', '')}".strip()
                row = cache.player(p["id"], name=name or None, position=p.get("positionCode"),
                                   team_id=team.id, headshot_url=p.get("headshot"))
                rostered.add(row.id)
    db.commit()
    if rostered and not failed:
        detach_unrostered(db, "nhl", rostered, log)


def _current_stats(db, league, version) -> set:
    """Games whose stored stat lines are at `version` (a --full run re-reads the rest)."""
    from sqlalchemy import String, cast
    old = {gid for (gid,) in db.query(LeaguePlayerGameStat.game_id).filter(
        LeaguePlayerGameStat.league == league,
        ~cast(LeaguePlayerGameStat.stats, String).like(f'%"_v": {version}%')).distinct()}
    have = {gid for (gid,) in db.query(LeaguePlayerGameStat.game_id).filter_by(league=league).distinct()}
    return have - old


def seed(db, client, start: date, end: date, log=print, restat: bool = False) -> dict:
    cache = Cache(db, LEAGUE)
    have_stats = ({gid for (gid,) in db.query(LeaguePlayerGameStat.game_id).filter_by(league=LEAGUE).distinct()}
                  if not restat else _current_stats(db, LEAGUE, src.STATS_VERSION))
    day, games, boxes = start, 0, 0
    while day <= end:
        sched = client.get(f"/v1/schedule/{day.isoformat()}")
        for d in sched.get("gameWeek") or []:
            for g in d.get("games") or []:
                row = store_schedule_game(cache, g)
                if row is None:
                    continue
                games += 1
                if g.get("gameState") in src.FINAL_STATES and row.id not in have_stats:
                    box = client.get(f"/v1/gamecenter/{g['id']}/boxscore")
                    try:
                        pbp = client.get(f"/v1/gamecenter/{g['id']}/play-by-play")
                    except Exception:  # noqa: BLE001 - faceoffs / PP points just stay 0
                        pbp = None
                    store_boxscore(db, cache, row, box, pbp)
                    boxes += 1
        db.commit()
        day += timedelta(days=7)
    log(f"  NHL {start} -> {end}: {games} games seen, {boxes} box scores stored")
    return {"games": games, "boxscores": boxes}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--season", type=int)
    args = ap.parse_args(argv)
    run_migrations(engine)
    client, db = src.NHLClient(), SessionLocal()
    today = clock.sports_today()
    now = current_season(today)
    try:
        if args.season or args.full:
            seasons = [args.season] if args.season else list(range(now - SEASONS_BACK, now + 1))
            for s in seasons:
                end = min(date(s + 1, 6, 30), today + timedelta(days=14))
                seed(db, client, date(s, 9, 25), end, restat=True)
        else:
            # Daily: the last 10 days (late results, corrections) and two weeks ahead.
            seed(db, client, today - timedelta(days=10), today + timedelta(days=14))
        refresh_rosters(db, client, Cache(db, LEAGUE))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
