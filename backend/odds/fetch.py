"""
Fetch posted player-prop lines into prop_lines. Run by .github/workflows/odds-refresh.yml.

    python -m odds.fetch                     # defaults below
    python -m odds.fetch --leagues nfl --hours 30 --dry-run

BUDGETED FOR THE FREE TIER (500 credits/month). Each game's props cost
[markets returned] x [regions], so the defaults are:

  leagues  nfl                  (NBA alone would need ~700/month - see below)
  markets  4 per league         (markets.DEFAULT_MARKETS)
  regions  us_dfs               (PrizePicks, Underdog, DK Pick6, Dabble)
  window   every game in the next 7 days, run once a day at 14:00 UTC
           (10am ET), so lines exist all week for people who bet early -
           not just on game day. Game-day fetches always run; EARLY ones
           are paced (--daily-need) so they only spend what game days
           won't need before the quota resets.

Game day alone is ~16 games x 4 markets = ~64 credits a week, ~280 a
month. Daily for every game all week is ~16 x 4 x 7 = ~450 a week, ~1,950
a month - beyond the free tier, so there the pacing keeps game days whole
and spends what's left on early lines (earliest games first); on the $30
20K plan nothing is held back. The event list
itself is free. Before every paid call the run checks the quota the API
reports and stops at ODDS_RESERVE (default 40) remaining, so a busy week
can't burn the month.

Plus NBA GAME lines (spreads + totals, for the slate board): one call for
the whole slate, 2 credits, ~60 a month. Total ~340 of 500.

On a paid plan: ODDS_LEAGUES=nfl,nba, ODDS_REGIONS=us_dfs,us, more markets
via ODDS_MARKETS, and a second daily run in the workflow.
"""
import argparse
import math
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import clock  # noqa: E402
from odds import markets as mk  # noqa: E402
from odds.client import BudgetExhausted, OddsClient, consensus_game_line, parse_props  # noqa: E402
from odds.matching import index_players, match_event, resolve  # noqa: E402
from odds.models import PropLine  # noqa: E402


def _parse_ts(value):
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _games_and_players(db, league, start_day, end_day):
    """Our upcoming games in the window, how to name their teams, and who plays for them."""
    if league == "nfl":
        from football.models import NFLGame, NFLPlayer, NFLTeam
        import football.roster as roster
        teams = {t.team_abbr: t.team_name for t in db.query(NFLTeam).all()}
        games = (db.query(NFLGame).filter(NFLGame.game_date >= start_day, NFLGame.game_date <= end_day,
                                          NFLGame.home_score.is_(None)).all())

        def name_of(g, side):
            return teams.get(g.home_team_abbr if side == "home" else g.away_team_abbr)

        current = db.query(NFLPlayer.roster_season).order_by(NFLPlayer.roster_season.desc()).first()
        current = current[0] if current else None

        def players_for(g):
            rows = (db.query(NFLPlayer.id, NFLPlayer.display_name, NFLPlayer.roster_season, NFLPlayer.roster_status)
                    .filter(NFLPlayer.team_abbr.in_([g.home_team_abbr, g.away_team_abbr])).all())
            return [(r.id, r.display_name) for r in rows
                    if roster.is_current(r.roster_season, r.roster_status, current)]
        return games, name_of, players_for

    if league == "nba":
        from basketball.models import Game, Player, PlayerGameStats, Team
        teams = {t.id: t.full_name for t in db.query(Team).all()}
        games = (db.query(Game).filter(Game.game_date >= start_day, Game.game_date <= end_day,
                                       Game.home_team_score.is_(None)).all())

        def name_of(g, side):
            return teams.get(g.home_team_id if side == "home" else g.away_team_id)

        def players_for(g):
            # Current ESPN rosters (database/nba_rosters.py) plus anyone who
            # played for either side in the last 60 days. Recent games alone
            # matched nobody on opening night - every line was dropped - and
            # missed players traded since they last played.
            sides = [g.home_team_id, g.away_team_id]
            rostered = db.query(Player.id, Player.full_name).filter(Player.team_id.in_(sides)).all()
            since = (g.game_date or clock.sports_today()) - timedelta(days=60)
            recent = (db.query(Player.id, Player.full_name).join(PlayerGameStats, PlayerGameStats.player_id == Player.id)
                      .join(Game, Game.id == PlayerGameStats.game_id)
                      .filter(PlayerGameStats.team_id.in_(sides), Game.game_date >= since).distinct().all())
            out = {r.id: r.full_name for r in recent}
            out.update({r.id: r.full_name for r in rostered})
            return list(out.items())
        return games, name_of, players_for

    # League-generic tables (NHL, MLB...): current rosters (team_id is kept
    # current by each seeder's roster refresh).
    from gamelines.models import LeagueGame, LeaguePlayer, LeagueTeam
    teams = {t.id: t.name for t in db.query(LeagueTeam).filter(LeagueTeam.league == league)}
    games = (db.query(LeagueGame).filter(LeagueGame.league == league, LeagueGame.game_date >= start_day,
                                         LeagueGame.game_date <= end_day, LeagueGame.home_score.is_(None)).all())

    def name_of(g, side):
        return teams.get(g.home_team_id if side == "home" else g.away_team_id)

    from gamelines.soccer_identity import club_team_ids, player_league

    def players_for(g):
        # Soccer: one player across competitions, so his team row may be another competition's.
        clubs = set(club_team_ids(db, league, g.home_team_id)) | set(club_team_ids(db, league, g.away_team_id))
        rows = (db.query(LeaguePlayer.id, LeaguePlayer.name)
                .filter(LeaguePlayer.league == player_league(league), LeaguePlayer.team_id.in_(list(clubs))).all())
        return [(r.id, r.name) for r in rows]
    return games, name_of, players_for

    raise ValueError(f"No odds support for league {league!r}")


def upsert_lines(db, league, game_id, rows, fetched_at):
    n = 0
    for subject, market, book, line, over, under, source_name in rows:
        rec = (db.query(PropLine).filter_by(league=league, game_ref=str(game_id), subject_ref=str(subject),
                                            market=market, book=book).one_or_none())
        if rec is None:
            rec = PropLine(league=league, game_ref=str(game_id), subject_ref=str(subject), market=market, book=book)
            db.add(rec)
        rec.line, rec.over_price, rec.under_price = line, over, under
        rec.fetched_at, rec.source_player = fetched_at, source_name
        n += 1
    return n


def _last_fetch(db, league, game_id):
    from sqlalchemy import func
    t = (db.query(func.max(PropLine.fetched_at))
         .filter(PropLine.league == league, PropLine.game_ref == str(game_id)).scalar())
    if t is not None and t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t


def days_left_in_cycle(now, reset_day=1):
    """Days until the monthly quota resets (on `reset_day` of the month)."""
    y, m = now.year, now.month
    if now.day >= reset_day:
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    reset = datetime(y, m, min(reset_day, 28), tzinfo=timezone.utc)
    return max(1, math.ceil((reset - now).total_seconds() / 86400))


def fetch_league(db, client, league, hours, markets, regions, reserve, now=None, log=print, dry_run=False,
                 min_age_hours=0, game_day_hours=24, daily_need=0, reset_day=1):
    """
    Lines for every game kicking off within `hours`, soonest first.

    Two kinds of fetch, so lines exist all week without risking game day:
      game day  kicks off within `game_day_hours` - always fetched (down to
                `reserve`), the line people bet closest to kickoff
      early     later in the week - fetched only while the quota is on pace:
                remaining after this call must still cover `daily_need`
                credits for every day left in the cycle, plus the reserve.
                On the free tier that trims early fetches automatically;
                on a paid plan it never binds.
    `min_age_hours` skips a game fetched that recently (two crons on one day
    don't pay twice).
    """
    now = now or datetime.now(timezone.utc)
    sport = mk.ODDS_SPORT[league]
    odds_markets = [mk.ODDS_MARKETS[league][m] for m in markets if m in mk.ODDS_MARKETS[league]]
    events = client.events(sport)                                   # free
    soon = sorted((e for e in events
                   if (t := _parse_ts(e.get("commence_time"))) and now <= t <= now + timedelta(hours=hours)),
                  key=lambda e: _parse_ts(e["commence_time"]))
    log(f"[{league}] {len(events)} events listed, {len(soon)} kick off in the next {hours}h")
    if not soon:
        return {"games": 0, "lines": 0, "unmatched_players": 0, "unmatched_events": 0}

    days = [clock.et_date(_parse_ts(e["commence_time"])) for e in soon]
    games, name_of, players_for = _games_and_players(db, league, min(days) - timedelta(days=1),
                                                     max(days) + timedelta(days=1))
    stats = {"games": 0, "lines": 0, "unmatched_players": 0, "unmatched_events": 0,
             "skipped_recent": 0, "skipped_pace": 0}
    held_back = days_left_in_cycle(now, reset_day) * daily_need
    unmatched_names = set()
    for e in soon:
        game = match_event(e, games, name_of, lambda ts: clock.et_date(_parse_ts(ts)),
                           loose=league not in ("nfl", "nba"))
        if game is None:
            stats["unmatched_events"] += 1
            log(f"  ? no game for {e.get('away_team')} @ {e.get('home_team')} {e.get('commence_time')}")
            continue
        cost = len(odds_markets) * len(regions)
        last = _last_fetch(db, league, game.id)
        if min_age_hours and last is not None and now - last < timedelta(hours=min_age_hours):
            stats["skipped_recent"] += 1
            continue
        game_day = _parse_ts(e["commence_time"]) - now <= timedelta(hours=game_day_hours)
        if (not game_day and daily_need and client.remaining is not None
                and client.remaining - cost < reserve + held_back):
            stats["skipped_pace"] += 1
            log(f"  {e.get('away_team')} @ {e.get('home_team')}: early fetch skipped - "
                f"{client.remaining} left, {held_back} held back for game days this cycle")
            continue
        if client.remaining is not None and client.remaining - cost < reserve:
            log(f"  stopping: {client.remaining} credits left, reserve is {reserve}")
            raise BudgetExhausted("reserve reached")
        if dry_run:
            log(f"  (dry run) would fetch {e.get('away_team')} @ {e.get('home_team')} for up to {cost} credits")
            continue
        data = client.event_odds(sport, e["id"], odds_markets, regions)
        idx = index_players(players_for(game))
        rows = []
        for book, mkey, player, line, over, under in parse_props(data):
            ours = mk.ours_for(league, mkey)
            pid = resolve(idx, player)
            if ours is None:
                continue
            if pid is None:
                stats["unmatched_players"] += 1
                unmatched_names.add(player)
                continue
            rows.append((pid, ours, book, line, over, under, player))
        stats["lines"] += upsert_lines(db, league, game.id, rows, now)
        stats["games"] += 1
        db.commit()
        log(f"  {e.get('away_team')} @ {e.get('home_team')}: {len(rows)} lines"
            f" (credits left: {client.remaining})")
    if unmatched_names:
        log(f"  names not matched to a roster player (skipped, not guessed): {sorted(unmatched_names)[:25]}")
    return stats


FIXED_SPREAD_LEAGUES = {"nhl", "mlb"}


def fetch_game_lines(db, client, league, reserve, now=None, log=print, dry_run=False):
    """
    Spreads + totals for every listed game of one league in ONE call
    (~2 credits; markets that come back empty aren't charged), as the
    median across US books. NBA -> basketball_games; NHL / MLB / soccer ->
    league_games.market_home_margin / market_total, which the game pages,
    Game Radar and "Our lean" read. CFB and the NFL get theirs free elsewhere.
    """
    if league == "nba":
        return fetch_nba_game_lines(db, client, reserve, now=now, log=log, dry_run=dry_run)
    from gamelines.models import LeagueGame, LeagueTeam
    sport = mk.ODDS_SPORT.get(league)
    if not sport:
        return {"games": 0}
    now = now or datetime.now(timezone.utc)
    if client.remaining is not None and client.remaining - 2 < reserve:
        raise BudgetExhausted("reserve reached")
    if dry_run:
        log(f"[{league} lines] (dry run) would fetch spreads+totals for ~2 credits")
        return {"games": 0}
    # The NHL puck line and MLB run line are fixed at +-1.5 - a price, not an
    # expected margin - so storing them as one would make "Our lean" compare
    # the model's margin with a constant. Totals only there (1 credit).
    fixed_spread = league in FIXED_SPREAD_LEAGUES
    events = client.odds(sport, ["totals"] if fixed_spread else ["spreads", "totals"], ["us"])
    days = [clock.et_date(_parse_ts(e.get("commence_time"))) for e in events if e.get("commence_time")]
    if not days:
        log(f"[{league} lines] nothing listed")
        return {"games": 0}
    teams = {t.id: t.name for t in db.query(LeagueTeam).filter(LeagueTeam.league == league)}
    games = (db.query(LeagueGame).filter(LeagueGame.league == league,
                                         LeagueGame.game_date >= min(days) - timedelta(days=1),
                                         LeagueGame.game_date <= max(days) + timedelta(days=1),
                                         LeagueGame.home_score.is_(None)).all())

    def name_of(g, side):
        return teams.get(g.home_team_id if side == "home" else g.away_team_id)

    n = 0
    for e in events:
        g = match_event(e, games, name_of, lambda ts: clock.et_date(_parse_ts(ts)), loose=True)
        margin, total = consensus_game_line(e)
        if g is None:
            log(f"  ? no game for {e.get('away_team')} @ {e.get('home_team')}")
            continue
        if margin is None and total is None:
            continue
        if margin is not None and not fixed_spread:
            g.market_home_margin = margin
        if total is not None:
            g.market_total = total
        n += 1
    db.commit()
    log(f"[{league} lines] {n} of {len(events)} games updated (credits left: {client.remaining})")
    return {"games": n}


def fetch_nba_game_lines(db, client, reserve, now=None, log=print, dry_run=False):
    """
    NBA spreads + totals for every listed game in ONE call (2 credits), onto
    basketball_games. The NFL gets these free from nflverse; the NBA has no
    such source, and the slate board needs them.
    """
    from basketball.models import Game, Team
    now = now or datetime.now(timezone.utc)
    if client.remaining is not None and client.remaining - 2 < reserve:
        raise BudgetExhausted("reserve reached")
    if dry_run:
        log("[nba lines] (dry run) would fetch spreads+totals for ~2 credits")
        return {"games": 0}
    events = client.odds("basketball_nba", ["spreads", "totals"], ["us"])
    teams = {t.id: t.full_name for t in db.query(Team).all()}
    days = [clock.et_date(_parse_ts(e.get("commence_time"))) for e in events if e.get("commence_time")]
    if not days:
        return {"games": 0}
    games = (db.query(Game).filter(Game.game_date >= min(days) - timedelta(days=1),
                                   Game.game_date <= max(days) + timedelta(days=1),
                                   Game.home_team_score.is_(None)).all())

    def name_of(g, side):
        return teams.get(g.home_team_id if side == "home" else g.away_team_id)

    n = 0
    for e in events:
        g = match_event(e, games, name_of, lambda ts: clock.et_date(_parse_ts(ts)))
        margin, total = consensus_game_line(e)
        if g is None or (margin is None and total is None):
            continue
        g.spread_line, g.total_line, g.lines_updated_at = margin, total, now
        n += 1
    db.commit()
    log(f"[nba lines] {n} of {len(events)} games updated (credits left: {client.remaining})")
    return {"games": n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--leagues", default=os.getenv("ODDS_LEAGUES", "nfl"))
    ap.add_argument("--hours", type=int, default=int(os.getenv("ODDS_HOURS", "24")))
    ap.add_argument("--regions", default=os.getenv("ODDS_REGIONS", "us_dfs"))
    ap.add_argument("--markets", default=os.getenv("ODDS_MARKETS", ""),
                    help="Comma list of OUR market keys; default per league in odds/markets.py")
    ap.add_argument("--reserve", type=int, default=int(os.getenv("ODDS_RESERVE", "40")))
    ap.add_argument("--min-age-hours", type=float, default=float(os.getenv("ODDS_MIN_AGE_HOURS", "0")),
                    help="Skip a game whose lines were fetched this recently")
    ap.add_argument("--daily-need", type=int, default=int(os.getenv("ODDS_DAILY_NEED", "0")),
                    help="Credits a day to hold back for game-day fetches; early-week fetches only "
                         "spend above that pace. 0 = no pacing (paid plans)")
    ap.add_argument("--reset-day", type=int, default=int(os.getenv("ODDS_RESET_DAY", "1")),
                    help="Day of the month the quota resets")
    ap.add_argument("--game-lines", default=os.getenv("ODDS_GAME_LINES", "nba"),
                    help="Leagues to fetch spreads/totals for (~2 credits a call each): nba, nhl, mlb, "
                         "epl, laliga, bundesliga, seriea, ligue1, ucl. NFL and CFB get theirs free elsewhere.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    from database.base import Base
    from database.db_updater import SessionLocal, engine
    from database.schema_migrations import run_migrations
    Base.metadata.create_all(bind=engine, tables=[PropLine.__table__])
    run_migrations(engine)

    client = OddsClient()
    regions = [r.strip() for r in args.regions.split(",") if r.strip()]
    db = SessionLocal()
    try:
        for gl in [x.strip() for x in args.game_lines.split(",") if x.strip()]:
            try:
                fetch_game_lines(db, client, gl, args.reserve, dry_run=args.dry_run)
            except BudgetExhausted as exc:
                print(f"::warning::{exc} - {gl} game lines skipped")
                break
            except Exception as exc:  # noqa: BLE001 - one league's lines never stop the props
                db.rollback()
                print(f"::warning::{gl} game lines failed: {type(exc).__name__}: {exc}")
        for league in [x.strip() for x in args.leagues.split(",") if x.strip()]:
            chosen = ([m.strip() for m in args.markets.split(",") if m.strip()]
                      or list(mk.DEFAULT_MARKETS[league]))
            try:
                s = fetch_league(db, client, league, mk.horizon_hours(league, args.hours), chosen, regions, args.reserve,
                                 dry_run=args.dry_run, min_age_hours=args.min_age_hours,
                                 daily_need=args.daily_need, reset_day=args.reset_day)
                print(f"[{league}] {s}")
            except BudgetExhausted as exc:
                print(f"::warning::{exc} - stopped early to protect the monthly quota")
                break
    finally:
        db.close()
    print(f"Credits used this run: {client.spent_this_run}; remaining this month: {client.remaining}")


if __name__ == "__main__":
    main()
