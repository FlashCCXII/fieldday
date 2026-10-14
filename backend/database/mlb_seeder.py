#!/usr/bin/env python3
"""
Seed MLB teams, games (with probable pitchers), player box scores into the
league-generic tables from MLB's Stats API (gamelines/mlb_source.py).

  python database/mlb_seeder.py            last 10 days + next 10 (daily job)
  python database/mlb_seeder.py --full     last season and this one
  python database/mlb_seeder.py --season 2025

Resumable: finished games already holding box scores are skipped.
"""
import argparse
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import clock  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from gamelines import mlb_source as src  # noqa: E402
from gamelines.models import LeaguePlayerGameStat  # noqa: E402
from gamelines.store import Cache  # noqa: E402

LEAGUE = "mlb"
SEASONS_BACK = 1


def _team(cache, t):
    t = t.get("team") or {}
    abbr = t.get("abbreviation")
    return cache.team(t["id"], name=t.get("name") or abbr or str(t["id"]), abbr=abbr,
                      mascot=t.get("teamName"), color=src.COLORS.get(abbr))


# detailedState values for games that won't be played as scheduled.
VOID_STATES = {"cancelled", "canceled", "postponed", "suspended"}


def _placeholder(t: dict) -> bool:
    """An undecided playoff slot ("NL Low Seed", "Winner of ...")."""
    from gamelines.engine import _PLACEHOLDER
    team = t.get("team") or {}
    return not team.get("abbreviation") or bool(_PLACEHOLDER.search(team.get("name") or ""))


def seed(db, client, start: date, end: date, log=print, restat: bool = False) -> dict:
    from gamelines.models import LeagueGame
    from database.nhl_seeder import _current_stats
    cache = Cache(db, LEAGUE)
    have = ({gid for (gid,) in db.query(LeaguePlayerGameStat.game_id).filter_by(league=LEAGUE).distinct()}
            if not restat else _current_stats(db, LEAGUE, src.STATS_VERSION))
    games = boxes = 0
    d = start
    while d <= end:
        chunk_end = min(end, d + timedelta(days=13))
        sched = client.get("/api/v1/schedule", sportId=1, startDate=d.isoformat(), endDate=chunk_end.isoformat(),
                           gameType=",".join(src.GAME_TYPES), hydrate="probablePitcher,team")
        seen = set()
        for day in sched.get("dates") or []:
            for g in day.get("games") or []:
                if _placeholder(g["teams"]["home"]) or _placeholder(g["teams"]["away"]):
                    continue                     # matchup not set yet - stored once it is
                seen.add(str(g["gamePk"]))
                home, away = _team(cache, g["teams"]["home"]), _team(cache, g["teams"]["away"])
                status = (g.get("status") or {})
                state = (status.get("detailedState") or "").lower()
                void = state in VOID_STATES
                final = status.get("abstractGameState") == "Final" and not void
                start_utc = datetime.fromisoformat(g["gameDate"].replace("Z", "+00:00")) if g.get("gameDate") else None
                pp_h = (g["teams"]["home"].get("probablePitcher") or {}).get("id")
                pp_a = (g["teams"]["away"].get("probablePitcher") or {}).get("id")
                row = cache.game(
                    g["gamePk"], season=int(g["season"]), season_type=src.GAME_TYPES.get(g.get("gameType")),
                    start_time=start_utc, game_date=date.fromisoformat(g["officialDate"]),
                    home_team_id=home.id, away_team_id=away.id,
                    home_score=g["teams"]["home"].get("score") if final else None,
                    away_score=g["teams"]["away"].get("score") if final else None, completed=final,
                    extra={"probable_home": pp_h, "probable_away": pp_a,
                           "series": g.get("seriesDescription"),
                           # gamelines/engine.is_void hides cancelled / not-needed games.
                           "status": status.get("detailedState")})
                games += 1
                if final and row.id not in have:
                    box = client.get(f"/api/v1/game/{g['gamePk']}/boxscore")
                    for side, team in (("home", home), ("away", away)):
                        for entry in ((box.get("teams") or {}).get(side) or {}).get("players", {}).values():
                            line = src.player_line(entry)
                            if line is None:
                                continue
                            stats, usage, starter = line
                            person = entry.get("person") or {}
                            p = cache.player(person["id"], name=person.get("fullName") or str(person["id"]),
                                             position=(entry.get("position") or {}).get("abbreviation"),
                                             team_id=team.id)
                            cache.stat(row.id, p.id, team_id=team.id, usage=usage, starter=starter, stats=stats)
                    boxes += 1
        # An unplayed game the schedule no longer lists (an "if necessary"
        # playoff game after the series ended, a placeholder replaced by the
        # real matchup): marked removed so it never shows as upcoming.
        for stale in (db.query(LeagueGame).filter(LeagueGame.league == LEAGUE, LeagueGame.game_date >= d,
                                                  LeagueGame.game_date <= chunk_end, LeagueGame.home_score.is_(None))):
            if stale.ext_id not in seen:
                stale.extra = {**(stale.extra or {}), "status": "Removed"}
        db.commit()
        d = chunk_end + timedelta(days=1)
    log(f"  MLB {start} -> {end}: {games} games, {boxes} box scores")
    return {"games": games, "boxscores": boxes}


def refresh_rosters(db, client, today: date, log=print):
    """
    Current teams from each club's roster: the active roster in season
    (postseason included), the 40-man otherwise. Box scores only say where a
    player LAST played, which in spring is last season's club.
    """
    from gamelines.store import detach_unrostered
    cache = Cache(db, LEAGUE)
    in_season = date(today.year, 3, 15) <= today <= date(today.year, 11, 10)
    kind = "active" if in_season else "40Man"
    rostered, failed = set(), 0
    for ext_id, team in list(cache.teams.items()):
        try:
            r = client.get(f"/api/v1/teams/{ext_id}/roster", rosterType=kind)
        except Exception as exc:  # noqa: BLE001
            log(f"  roster {team.abbr or ext_id}: {type(exc).__name__}")
            failed += 1
            continue
        for e in r.get("roster") or []:
            person = e.get("person") or {}
            if "id" not in person:
                continue
            row = cache.player(person["id"], name=person.get("fullName") or None,
                               position=(e.get("position") or {}).get("abbreviation"), team_id=team.id)
            rostered.add(row.id)
    db.commit()
    log(f"  MLB {kind} rosters: {len(rostered)} players on {len(cache.teams) - failed} teams")
    if rostered and not failed:
        detach_unrostered(db, LEAGUE, rostered, log)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--season", type=int)
    args = ap.parse_args(argv)
    run_migrations(engine)
    client, db = src.MLBClient(), SessionLocal()
    today = clock.sports_today()
    try:
        if args.season or args.full:
            now = today.year
            for s in ([args.season] if args.season else range(now - SEASONS_BACK, now + 1)):
                seed(db, client, date(s, 3, 15), min(date(s, 11, 10), today + timedelta(days=10)), restat=True)
        else:
            seed(db, client, today - timedelta(days=10), today + timedelta(days=10))
        refresh_rosters(db, client, today)
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
