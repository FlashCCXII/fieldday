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
from gamelines.models import LeagueGame, LeagueTeam  # noqa: E402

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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true",
                        help=f"The last {SEASONS_BACK} seasons plus the current one.")
    parser.add_argument("--season", type=int)
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine, tables=[LeagueTeam.__table__, LeagueGame.__table__])
    run_migrations(engine)

    now = current_season()
    seasons = [args.season] if args.season else full_seasons() if args.full else [now]
    client = src.CFBDClient()
    db = SessionLocal()
    print(f"CFB seed: seasons {seasons}")
    try:
        for season in seasons:
            seed_season(db, client, season)
    except SignCheckFailed as exc:
        print(f"::error::{exc}")
        return 1
    finally:
        db.close()
    print(f"CFBD calls this run: {client.calls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
