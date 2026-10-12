#!/usr/bin/env python3
"""
Seed WNBA teams, games (preseason / regular / playoffs), player box scores and
current rosters from ESPN's public API (gamelines/espn_source.py) into the
league-generic tables.

  python database/wnba_seeder.py            this season (daily job)
  python database/wnba_seeder.py --full     last season and this one

One schedule request per season; box scores only for finished games without
stats (resumable). Playoff games are season_type "postseason", so records
show the series score (core/records.league_series) and the regular-season
record stays the regular season's. Undecided playoff slots aren't stored.
"""
import argparse
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import clock  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from gamelines import espn_source as src  # noqa: E402
from gamelines.models import LeaguePlayerGameStat  # noqa: E402
from gamelines.store import Cache, detach_unrostered  # noqa: E402

LEAGUE = "wnba"


def current_season(today: date = None) -> int:
    return (today or date.today()).year          # May-October, one calendar year


def _team(cache, t):
    return cache.team(t["id"], name=t.get("displayName") or t.get("name") or t.get("abbreviation"),
                      abbr=t.get("abbreviation"), mascot=t.get("name"),
                      color=src.color(t.get("color")), alt_color=src.color(t.get("alternateColor")))


def _placeholder(t: dict) -> bool:
    from gamelines.engine import _PLACEHOLDER
    return not t.get("id") or not t.get("abbreviation") or bool(_PLACEHOLDER.search(t.get("displayName") or ""))


def store_boxscore(db, cache, game, summary) -> int:
    n = 0
    for side in (summary.get("boxscore") or {}).get("players") or []:
        team = cache.teams.get(str((side.get("team") or {}).get("id")))
        if team is None:
            continue
        for block in side.get("statistics") or []:
            keys = block.get("keys") or []
            for a in block.get("athletes") or []:
                if a.get("didNotPlay") or not a.get("stats"):
                    continue
                stats = src.player_line(keys, a["stats"])
                if not stats.get("minutes"):
                    continue
                ath = a.get("athlete") or {}
                p = cache.player(ath["id"], name=ath.get("displayName") or str(ath["id"]),
                                 position=(ath.get("position") or {}).get("abbreviation"),
                                 headshot_url=(ath.get("headshot") or {}).get("href"))
                if p.team_id is None:
                    p.team_id = team.id
                cache.stat(game.id, p.id, team_id=team.id, usage=stats["minutes"],
                           starter=bool(a.get("starter")), stats=stats)
                n += 1
    return n


def seed(db, client, season: int, log=print) -> dict:
    cache = Cache(db, LEAGUE)
    have = {gid for (gid,) in db.query(LeaguePlayerGameStat.game_id).filter_by(league=LEAGUE).distinct()}
    data = client.get("/scoreboard", dates=str(season), limit=1000) or {}
    games = boxes = 0
    seen = set()
    for e in data.get("events") or []:
        comp = (e.get("competitions") or [{}])[0]
        sides = {c.get("homeAway"): c for c in comp.get("competitors") or []}
        if "home" not in sides or "away" not in sides:
            continue
        if _placeholder(sides["home"].get("team") or {}) or _placeholder(sides["away"].get("team") or {}):
            continue
        st = (e.get("status") or {}).get("type") or {}
        void = st.get("name") in src.VOID
        final = bool(st.get("completed")) and not void
        home, away = _team(cache, sides["home"]["team"]), _team(cache, sides["away"]["team"])
        start = datetime.fromisoformat(e["date"].replace("Z", "+00:00")) if e.get("date") else None
        score = lambda c: int(c["score"]) if final and str(c.get("score", "")).isdigit() else None  # noqa: E731
        notes = [n.get("headline") for n in comp.get("notes") or [] if n.get("headline")]
        row = cache.game(e["id"], season=(e.get("season") or {}).get("year") or season,
                         season_type=src.SEASON_TYPES.get((e.get("season") or {}).get("type"), "regular"),
                         start_time=start, game_date=clock.et_date(start) if start else None,
                         neutral_site=bool(comp.get("neutralSite")), home_team_id=home.id, away_team_id=away.id,
                         home_score=score(sides["home"]), away_score=score(sides["away"]), completed=final,
                         extra={"status": "Cancelled" if void else st.get("description"),
                                "note": notes[0] if notes else None,
                                "series": (comp.get("series") or {}).get("summary")})
        games += 1
        seen.add(str(e["id"]))
        if final and row.id not in have:
            summary = client.get("/summary", event=e["id"])
            if summary:
                store_boxscore(db, cache, row, summary)
                boxes += 1
                if boxes % 25 == 0:
                    db.commit()
    # ESPN drops "if necessary" playoff games once a series is decided (the
    # semifinal Game 4s and 5s after a sweep). This call returns the whole
    # season, so any unplayed game it no longer lists won't be played - mark
    # it, or it lingers as "upcoming" and the old series shows instead of
    # the next one (gamelines/engine.is_void).
    if data.get("events"):
        from gamelines.models import LeagueGame
        for stale in (db.query(LeagueGame).filter(LeagueGame.league == LEAGUE, LeagueGame.season == season,
                                                  LeagueGame.home_score.is_(None))):
            if stale.ext_id not in seen:
                stale.extra = {**(stale.extra or {}), "status": "Removed"}
    db.commit()
    log(f"  WNBA {season}: {games} games, {boxes} box scores")
    return {"games": games, "boxscores": boxes}


def refresh_rosters(db, client, log=print):
    """Current teams from each club's roster; anyone on none loses last season's team."""
    cache = Cache(db, LEAGUE)
    data = client.get("/teams") or {}
    teams = [t["team"] for s in data.get("sports") or [] for lg in s.get("leagues") or [] for t in lg.get("teams") or []]
    rostered, failed = set(), 0
    for t in teams:
        team = _team(cache, t)
        try:
            r = client.get(f"/teams/{t['id']}/roster")
        except Exception as exc:  # noqa: BLE001
            log(f"  roster {t.get('abbreviation')}: {type(exc).__name__}")
            failed += 1
            continue
        for a in (r or {}).get("athletes") or []:
            row = cache.player(a["id"], name=a.get("displayName"), position=(a.get("position") or {}).get("abbreviation"),
                               team_id=team.id, headshot_url=(a.get("headshot") or {}).get("href"))
            rostered.add(row.id)
    db.commit()
    log(f"  WNBA rosters: {len(rostered)} players on {len(teams) - failed} teams")
    if rostered and not failed:
        detach_unrostered(db, LEAGUE, rostered, log)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--season", type=int)
    args = ap.parse_args(argv)
    run_migrations(engine)
    client, db = src.ESPNClient(), SessionLocal()
    now = current_season(clock.sports_today())
    try:
        seasons = [args.season] if args.season else ([now - 1, now] if args.full else [now])
        for s in seasons:
            seed(db, client, s)
        refresh_rosters(db, client)
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
