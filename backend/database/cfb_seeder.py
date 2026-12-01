#!/usr/bin/env python3
"""
Seed college football (FBS) teams, games and closing lines from CFBD into the
league-generic tables (gamelines/models.py).

  python database/cfb_seeder.py              current season (the daily job)
  python database/cfb_seeder.py --full       the last SEASONS_BACK seasons + this one
  python database/cfb_seeder.py --season 2024

Upserts on (league, ext_id) and never truncates: bets reference games by
league_games.id, which must survive every reseed.

Every season is checked before it's committed: implied home margins must
correlate positively with actual results (see gamelines/cfb_source.py on the
spread sign). A failed check exits non-zero and stores nothing for that season.
"""

import argparse
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from gamelines import cfb_source as src  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

LEAGUE = "cfb"
# How far back history goes. Kept short on purpose: with NIL and the transfer
# portal, rosters turn over far faster than they used to, so a team three
# years ago says little about the team now. The rating model itself only
# reads this season and last (gamelines/ratings.py); the extra seasons exist
# so the backtest has enough games to test on.
SEASONS_BACK = 3
MIN_SIGN_CORRELATION = 0.2     # real closing lines sit around 0.6


class SignCheckFailed(RuntimeError):
    pass


def current_season(today: date = None) -> int:
    today = today or date.today()
    # The season is named for the autumn it starts in; bowls run into January.
    return today.year if today.month >= 7 else today.year - 1


def full_seasons(today: date = None) -> list:
    now = current_season(today)
    return list(range(now - SEASONS_BACK, now + 1))


def _upsert(db, model, key_fields: dict, values: dict):
    row = db.query(model).filter_by(**key_fields).one_or_none()
    if row is None:
        row = model(**key_fields, **values)
        db.add(row)
    else:
        for k, v in values.items():
            if v is not None or k in ("home_score", "away_score"):
                setattr(row, k, v)
    return row


def seed_season(db, client, season: int, log=print) -> dict:
    games = client.get("/games", year=season, seasonType="both")
    lines = client.get("/lines", year=season, seasonType="both")
    fbs = src.parse_fbs_teams(client.get("/teams/fbs", year=season))

    games = [g for g in games if src.involves_fbs(g)]
    teams = src.teams_from_games(games)
    for ext, info in fbs.items():
        teams[ext] = {**teams.get(ext, {}), **{k: v for k, v in info.items() if v is not None}}

    team_rows = {}
    for ext, info in teams.items():
        values = {k: v for k, v in info.items() if k != "ext_id"}
        values.setdefault("name", ext)
        team_rows[ext] = _upsert(db, LeagueTeam, {"league": LEAGUE, "ext_id": ext}, values)
    db.flush()                                     # ids for the games below

    line_by_game = {}
    for lg in lines:
        picked = src.pick_line(lg.get("lines"), lg.get("homeTeam"), lg.get("awayTeam"))
        if picked:
            line_by_game[str(lg["id"])] = picked

    stored = with_line = 0
    check_pairs = []
    for g in games:
        p = src.parse_game(g)
        if p["game_date"] is None:
            continue
        line = line_by_game.get(p["ext_id"]) or {}
        values = {
            "season": p["season"], "week": p["week"], "season_type": p["season_type"],
            "start_time": p["start_time"], "game_date": p["game_date"],
            "neutral_site": p["neutral_site"], "conference_game": p["conference_game"],
            "home_team_id": team_rows[p["home_ext"]].id,
            "away_team_id": team_rows[p["away_ext"]].id,
            "home_score": p["home_score"], "away_score": p["away_score"],
            "completed": p["completed"],
            "market_home_margin": line.get("home_margin"),
            "market_total": line.get("total"),
            "market_provider": line.get("provider"),
        }
        _upsert(db, LeagueGame, {"league": LEAGUE, "ext_id": p["ext_id"]}, values)
        stored += 1
        if line.get("home_margin") is not None:
            with_line += 1
            if p["completed"] and p["home_score"] is not None and p["away_score"] is not None:
                check_pairs.append((line["home_margin"], p["home_score"] - p["away_score"]))

    corr = src.sign_check(check_pairs)
    if corr is not None and corr < MIN_SIGN_CORRELATION:
        db.rollback()
        raise SignCheckFailed(
            f"{season}: implied home margins correlate {corr:+.2f} with results "
            f"over {len(check_pairs)} games - the spread sign is probably inverted. "
            "Nothing stored for this season.")
    db.commit()
    summary = {"season": season, "games": stored, "with_line": with_line,
               "teams": len(teams), "sign_corr": corr}
    log(f"  {season}: {stored} games ({with_line} with lines), {len(teams)} teams, "
        f"sign check {'n/a' if corr is None else f'{corr:+.2f}'}")
    return summary


def seed_player_stats(db, client, season: int, log=print, roster: dict = None) -> dict:
    """
    Player box scores (CFBD /games/players), one call per week that has
    finished games without stats yet - about 17 calls for a whole season, so
    the free tier's 1,000 a month is plenty. Positions come from CFBD's
    roster when it lists the player, else from usage (cfb_source.reconcile).

    BATCHED (1 Dec 2026): a week is ~4,000 player-games, and writing them one
    upsert at a time over the network ran ~400 rows a minute - the first full
    refresh stored 8 weeks in 90 minutes and timed out. A game with no stats
    yet has nothing to update, so each week is one insert of its new players
    and one multi-row insert of its stat rows.
    """
    from sqlalchemy import insert
    have = {gid for (gid,) in db.query(LeaguePlayerGameStat.game_id).filter(LeaguePlayerGameStat.league == LEAGUE).distinct()}
    games = (db.query(LeagueGame).filter(LeagueGame.league == LEAGUE, LeagueGame.season == season,
                                         LeagueGame.completed.is_(True), LeagueGame.home_score.isnot(None)).all())
    todo = sorted({(g.season_type or "regular", g.week) for g in games if g.id not in have and g.week is not None},
                  key=lambda x: (x[0] != "regular", x[1]))
    by_ext = {g.ext_id: g for g in games}
    players = {p.ext_id: p for p in db.query(LeaguePlayer).filter(LeaguePlayer.league == LEAGUE)}
    stored = weeks = 0
    skipped = []
    for season_type, week in todo:
        try:
            payload = client.get("/games/players", year=season, week=week, seasonType=season_type)
        except Exception as exc:  # noqa: BLE001 - one slow week never loses the rest; the next run retries it
            skipped.append(f"{season_type} {week}")
            log(f"    {season} {season_type} week {week}: skipped ({type(exc).__name__}) - next run retries it")
            continue
        weeks += 1
        lines = []                                   # (game, team_id, athlete id, name, stats)
        for game in src.parse_player_stats(payload):
            g = by_ext.get(game["game_ext"])
            if g is None or g.id in have:
                continue
            for side in game["sides"]:
                team_id = g.home_team_id if side["home_away"] == "home" else g.away_team_id if side["home_away"] == "away" else None
                if team_id is None:
                    continue
                for aid, p in side["players"].items():
                    lines.append((g, team_id, str(aid), p["name"], p["stats"]))
            have.add(g.id)
        # New players in one go (their ids come back from a single flush).
        new = {}
        for g, team_id, aid, name, stats in lines:
            pos = src.reconcile((roster or {}).get(aid), src.infer_position(stats))
            known = players.get(aid) or new.get(aid)
            if known is None:
                new[aid] = LeaguePlayer(league=LEAGUE, ext_id=aid, name=name or aid, team_id=team_id, position=pos)
            else:
                known.team_id = team_id                      # weeks run in order: the latest team wins
                if not known.position and pos:
                    known.position = pos
        if new:
            db.add_all(new.values())
            db.flush()
            players.update(new)
        rows = []
        for g, team_id, aid, name, stats in lines:
            pl = players[aid]
            st = src.fill_zeros(stats, pl.position)
            rows.append({"league": LEAGUE, "game_id": g.id, "player_id": pl.id, "team_id": team_id,
                         "usage": src.touches(st), "starter": None, "stats": st})
        if rows:
            db.execute(insert(LeaguePlayerGameStat), rows)
        db.commit()
        stored += len(rows)
        log(f"    {season} {season_type} week {week}: {len(rows)} player-games")
    log(f"  {season}: player stats for {weeks} week(s), {stored} player-games"
        + (f"; {len(skipped)} week(s) skipped, retried next run" if skipped else ""))
    return {"weeks": weeks, "player_games": stored, "skipped": skipped}


def seed_positions(db, client, season: int, log=print, roster: dict = None) -> dict:
    """Official positions from CFBD's roster (one call a season), cross-checked against usage.
    The roster wins; a player it doesn't list keeps the position read off his usage."""
    roster = roster if roster is not None else src.parse_roster(client.get("/roster", year=season))
    if not roster:
        log(f"  {season}: no roster returned - positions stay as read off usage")
        return {"roster": 0, "set": 0, "conflicts": 0}
    from collections import defaultdict
    from sqlalchemy import update
    conflicts = 0
    to_set = defaultdict(list)                 # position -> player ids: one UPDATE per position, not per player
    for pid, ext, pos in db.query(LeaguePlayer.id, LeaguePlayer.ext_id, LeaguePlayer.position).filter(
            LeaguePlayer.league == LEAGUE):
        official = roster.get(str(ext))
        if official is None or pos == official:
            continue
        if pos in ("QB", "RB", "WR", "TE") and official in ("QB", "RB", "WR", "TE"):
            conflicts += 1                     # usage said one thing, the roster another: the roster wins
        to_set[official].append(pid)
    for official, ids in to_set.items():
        for i in range(0, len(ids), 5000):
            db.execute(update(LeaguePlayer).where(LeaguePlayer.id.in_(ids[i:i + 5000])).values(position=official))
    db.commit()
    db.expire_all()
    changed = sum(len(v) for v in to_set.values())
    log(f"  {season}: roster positions for {changed} player(s) ({conflicts} differed from usage; roster used)")
    return {"roster": len(roster), "set": changed, "conflicts": conflicts}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true",
                        help=f"The last {SEASONS_BACK} seasons plus the current one.")
    parser.add_argument("--season", type=int)
    parser.add_argument("--no-players", action="store_true", help="Game lines only (skip player box scores).")
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine, tables=[LeagueTeam.__table__, LeagueGame.__table__,
                                                  LeaguePlayer.__table__, LeaguePlayerGameStat.__table__])
    run_migrations(engine)

    now = current_season()
    seasons = [args.season] if args.season else full_seasons() if args.full else [now]
    client = src.CFBDClient()
    db = SessionLocal()
    print(f"CFB seed: seasons {seasons}")
    try:
        for season in seasons:
            seed_season(db, client, season)
            if not args.no_players:
                roster = src.parse_roster(client.get("/roster", year=season))
                seed_player_stats(db, client, season, roster=roster)
                seed_positions(db, client, season, roster=roster)
    except SignCheckFailed as exc:
        print(f"::error::{exc}")
        return 1
    finally:
        db.close()
    print(f"CFBD calls this run: {client.calls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
