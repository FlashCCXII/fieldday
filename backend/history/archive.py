"""
Writing the projection archive (item 18) and settling it.

    python -m history.archive snapshot              # upcoming games, every sport (scheduled job)
    python -m history.archive snapshot --leagues nba,nhl
    python -m history.archive fill                  # actuals for finished games
    python -m history.archive reconstruct --season 2026 --week 3 [--through 5]

snapshot   every bookable player (core/top_picks.is_bookable_role) in every
           game that hasn't kicked off, a fixed set of markets per position -
           NOT only what users happened to open, or the accuracy numbers would
           describe a self-selected sample. Run midweek and again after
           inactives; scoring uses the last snapshot before kickoff. A row
           identical to the previous one (same model, line, projection and
           probability) is skipped, so a quiet day writes nothing.
fill       actual values from the same box scores bets settle on. No stat row
           (or no snaps and nothing recorded) = DNP: no actual, excluded from
           error metrics, shown as DNP.
reconstruct  weeks from before the archive existed: projections as_of the
           game date (point-in-time inputs) by the CURRENT model, labelled
           "reconstructed". Never touches a game that has live snapshots.
           Players are chosen by pre-game usage among those who appeared, so
           a reconstructed week has no DNPs by construction - another reason
           it's labelled.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from history.models import ProjectionSnapshot

ARCHIVE_MARKETS = {
    "QB": ["PASSING_YARDS", "PASSING_TDS", "PASS_COMPLETIONS", "PASS_ATTEMPTS", "INTERCEPTIONS",
           "RUSHING_YARDS"],
    "RB": ["RUSHING_YARDS", "RUSHING_ATTEMPTS", "RECEPTIONS", "RECEIVING_YARDS", "ANYTIME_TD"],
    "WR": ["RECEIVING_YARDS", "RECEPTIONS", "TARGETS", "ANYTIME_TD"],
    "TE": ["RECEIVING_YARDS", "RECEPTIONS", "TARGETS", "ANYTIME_TD"],
}
# Other sports: markets per position group (gamelines/props.py groups; the NBA
# has no positions, so one list).
LEAGUE_MARKETS = {
    "nba": {None: ["pts", "reb", "ast", "3pm", "pra"]},
    "wnba": {"player": ["POINTS", "REBOUNDS", "ASSISTS", "THREES"]},
    "nhl": {"skater": ["POINTS", "SHOTS_ON_GOAL", "ASSISTS"], "goalie": ["SAVES"]},
    "mlb": {"batter": ["HITS", "TOTAL_BASES", "HITS_RUNS_RBIS"], "pitcher": ["PITCHER_STRIKEOUTS", "PITCHER_OUTS"]},
    "cfb": {"passer": ["PASSING_YARDS", "PASS_COMPLETIONS", "PASS_ATTEMPTS", "PASSING_TDS"],
            "rusher": ["RUSHING_YARDS", "RUSHING_ATTEMPTS", "RUSH_REC_YARDS"],
            "receiver": ["RECEIVING_YARDS", "RECEPTIONS"]},
    # Every Top Picks market (main.GAMELINES_PICK_MARKETS) is here too, so picks have a track record.
    **{lg: {"forward": ["SHOTS", "SHOTS_ON_TARGET"],
            "midfielder": ["SHOTS", "SHOTS_ON_TARGET", "PASSES", "TACKLES"],
            "defender": ["SHOTS", "SHOTS_ON_TARGET", "PASSES", "TACKLES"], "keeper": ["SAVES"]}
       for lg in ("epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")},
}
ARCHIVE_LEAGUES = ("nfl", "nba", "wnba", "mlb", "nhl", "cfb", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")
# projection-snapshots.yml runs these in two parallel jobs (each with its own time limit),
# so a slow NBA/NHL night can't starve CFB and soccer. Every league is in exactly one.
SNAPSHOT_JOBS = {"core": ("nfl", "nba", "wnba", "mlb", "nhl"),
                 "cfb-soccer": ("cfb", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")}
# Reconstruction: how many per team, by pre-game usage.
RECONSTRUCT_DEPTH = {"QB": ("pass_attempts", 1), "RB": ("touches", 2), "WR": ("targets", 3), "TE": ("targets", 1)}
PREGAME_HOURS = 4          # a snapshot this close to kickoff is the "pregame" one


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _half_point(v: float) -> float:
    return max(0.5, int(v) + 0.5)


def _field(obj, *path):
    for p in path:
        if obj is None:
            return None
        obj = obj.get(p) if isinstance(obj, dict) else getattr(obj, p, None)
    return obj


def _ladder_p(ladder, line) -> Optional[float]:
    if not ladder or line is None:
        return None
    start, step = _field(ladder, "start"), _field(ladder, "step")
    over = _field(ladder, "over_pct") or []
    if start is None or not step:
        return None
    i = (line - start) / step
    if abs(i - round(i)) > 1e-6 or not 0 <= round(i) < len(over):
        return None
    return float(over[int(round(i))])


def _adjustments(proj) -> dict:
    out = {}
    for s in _field(proj, "breakdown") or []:
        key = _field(s, "key")
        if key in (None, "start", "final"):
            continue
        factor, delta = _field(s, "factor"), _field(s, "delta")
        if factor is not None and abs(factor - 1.0) < 1e-6:
            continue
        if factor is None and not delta:
            continue
        out[key] = {"label": _field(s, "label"), "factor": factor, "delta": delta}
    status = _field(proj, "analysis", "availability_status")
    if status:
        out["injury"] = status
    ctx = _field(proj, "defense_context", "text")
    if ctx:
        out["defense_context"] = ctx
    return out


def _project(db, league, player, market, line=None, direction=None, as_of=None):
    """The league's own projection for one player-market (the same call the
    matchup screen makes), optionally priced at a line."""
    if league == "nfl":
        from football.projection_engine import get_nfl_player_projection
        return get_nfl_player_projection(db, str(player["id"]), player["opponent_id"], market,
                                         player["is_home"], line, direction, as_of=as_of)
    if league == "nba":
        from basketball.projection_engine import get_player_projection
        return get_player_projection(db, int(player["id"]), player["opponent_id"], market,
                                     player["is_home"], line, direction, as_of=as_of)
    from gamelines import props
    return props.price(db, league, int(player["id"]), market, player["opponent_id"], line, direction, as_of=as_of)


def _week_of(league, season, game_date):
    """NFL weeks are the schedule's. Elsewhere: Monday-Sunday weeks counted from
    the Monday on or before the league's season start (core/leagues.py)."""
    from datetime import date as _date
    from core import leagues
    (m, d), _ = leagues.get(league).season
    start = _date(season, m, d)
    monday = start - timedelta(days=start.weekday())
    return max(1, (game_date - monday).days // 7 + 1)


def _snapshot_row(db, *, game_meta, player, market, line_for, as_of=None, kind="live", run=None,
                  model_version=None, now=None, league="nfl", shadow_effects=None):
    proj = _project(db, league, player, market, as_of=as_of)
    if proj is None or (isinstance(proj, dict) and proj.get("error")):
        return None
    projected = _field(proj, "projected_stat")
    if projected is None:
        return None
    upper, lower = _field(proj, "upper_bound"), _field(proj, "lower_bound")
    recent = _field(proj, "analysis", "recent_avg") or 0.0
    line, source = line_for(player["id"], market, recent)
    p_over = _ladder_p(_field(proj, "ladder"), line)
    if p_over is None:
        priced = _project(db, league, player, market, line, "OVER", as_of=as_of)
        p_over = _field(priced, "likelihood", "percentage")
    adjustments = _adjustments(proj)
    if shadow_effects and league in ("nfl", "nba") and as_of is None:
        # Prospective shadow tests (docs/ABSENCE-ANALYSIS-PLAN.md): what the
        # frozen candidate model would have said. Stored, never shown.
        from sqlalchemy.exc import DBAPIError
        try:
            if league == "nfl":
                from football import tiered
                key = "shadow_tiered"
                sh = tiered.shadow(db, str(player["id"]), player.get("team_abbr"), game_meta.get("game_id"), market,
                                   player["opponent_id"], player["is_home"], shadow_effects)
            else:
                from basketball import shadow as nba_shadow
                key = "shadow_calibrated"
                sh = nba_shadow.shadow(db, player["id"], player["opponent_id"], market, player["is_home"],
                                       shadow_effects)
        except DBAPIError:
            raise                         # the caller rolls back and skips this market, as for any DB error
        except Exception as exc:  # noqa: BLE001 - the shadow never blocks a snapshot
            print(f"  shadow skipped for {player.get('name')} {market} ({type(exc).__name__}: {exc})")
            sh = None
        if sh:
            adjustments = {**(adjustments or {}), key: sh}
    return ProjectionSnapshot(
        league=league, **game_meta,
        player_id=str(player["id"]), player_name=player.get("name"), position=player.get("position"),
        team_abbr=player.get("team_abbr"), opponent_abbr=player.get("opponent_abbr"),
        is_home=bool(player["is_home"]), depth_rank=player.get("depth_rank"),
        market=market, projected=float(projected),
        lower=float(lower) if lower is not None else None, upper=float(upper) if upper is not None else None,
        sd=float(upper - projected) if upper is not None else None,
        line=line, line_source=source,
        p_over=float(p_over) if p_over is not None else None,
        p_under=round(100 - float(p_over), 1) if p_over is not None else None,
        consistency=_field(proj, "consistency", "level"),
        adjustments=adjustments, model_version=model_version,
        generated_at=now or _utcnow(), kind=kind, run=run,
    )


def _shadow_key(s: ProjectionSnapshot):
    """A new slice designation or a different shadow projection is a change worth a row."""
    adj = s.adjustments or {}
    sh = adj.get("shadow_tiered") or adj.get("shadow_calibrated")
    if not sh:
        return None
    return round(sh["on"][0], 2), tuple(sorted((str(a.get("tier") or a.get("player_id") or ""), a.get("status") or "")
                                               for a in sh.get("absent", [])))


def _same(a: ProjectionSnapshot, b: ProjectionSnapshot) -> bool:
    return (a.model_version == b.model_version and a.line == b.line
            and _shadow_key(a) == _shadow_key(b)
            and bool(a.top_pick) == bool(b.top_pick)
            and round(a.projected, 1) == round(b.projected, 1)
            and abs((a.p_over or 0) - (b.p_over or 0)) < 0.5)


# --- live snapshots ------------------------------------------------------------------

def _wanted(league, p, top_picks, main):
    """This player's archive markets, or [] if he isn't a player books list."""
    if league == "nfl":
        group = main.NFL_POSITION_GROUP.get((p.position or "").upper(), "")
        if group not in ARCHIVE_MARKETS or not top_picks.is_bookable_role("nfl", group, p.depth_rank, p.usage):
            return []
        return ARCHIVE_MARKETS[group]
    if league == "nba":
        if not top_picks.is_bookable_role("nba", None, p.depth_rank, p.usage):
            return []
        return LEAGUE_MARKETS["nba"][None]
    if not p.is_primary:
        return []
    return LEAGUE_MARKETS.get(league, {}).get(p.position_group, [])


def _season_of(db, league, m):
    if league == "nfl":
        from football.models import NFLGame
        return db.query(NFLGame.season).filter(NFLGame.id == m.game_id).scalar()
    if league == "nba":
        from core import records
        return records.nba_season_start(m.game_date).year
    return m.season


def snapshot_upcoming(db: Session, days: int = 8, now: Optional[datetime] = None, run: Optional[str] = None,
                      log=print, league: str = "nfl") -> dict:
    import main
    from core import clock, leagues, top_picks
    from core.model_version import model_version
    from odds import lookup as odds_lookup

    now = now or _utcnow()
    version = model_version(league)
    try:
        posted = odds_lookup.preload(db, league)
    except Exception:  # noqa: BLE001 - recent form stands in
        posted = lambda subject, market: []  # noqa: E731

    def line_for(pid, market, recent):
        p = posted(pid, market)
        if p:
            return float(p[0]["line"]), f"posted:{p[0]['book']}"
        return _half_point(recent), "recent"

    # The Top Picks list as users see it right now: snapshots of those
    # (player, market) pairs are flagged, so Past Weeks can show how the
    # picks we actually featured did.
    try:
        featured = {(int(p.game_id), str(p.player_id), str(p.prop).upper())
                    for p in main.get_top_picks(league=league, days=days, limit=25, game_id=None, db=db)}
    except Exception as exc:  # noqa: BLE001 - the archive never depends on it
        db.rollback()
        log(f"  top picks unavailable for flags: {type(exc).__name__}: {exc}")
        featured = set()

    if league == "nfl":
        # Game-time forecasts first, so these snapshots (and the live site)
        # project with the weather (football/weather.py).
        try:
            from football import weather
            weather.refresh(db, log=log)
        except Exception as exc:  # noqa: BLE001 - weather never blocks the archive
            db.rollback()
            log(f"  weather unavailable this run: {type(exc).__name__}: {exc}")

    shadow_effects = None
    if league in ("nfl", "nba"):
        try:
            if league == "nfl":
                from football import tiered
                shadow_effects = tiered.frozen_effects(db)
            else:
                from basketball import shadow as nba_shadow
                shadow_effects = nba_shadow.frozen(db)
        except Exception as exc:  # noqa: BLE001 - the shadow test never blocks the archive
            db.rollback()
            log(f"  shadow test off this run: {type(exc).__name__}: {exc}")

    written = skipped = games = 0
    for m in main.get_schedule(league=league, days=days, db=db):
        if m.home_score is not None or clock.has_started(m.start_at, now.replace(tzinfo=timezone.utc)):
            continue
        kickoff = (datetime.fromisoformat(m.start_at.replace("Z", "+00:00")).replace(tzinfo=None)
                   if m.start_at else None)
        this_run = run or ("pregame" if kickoff and kickoff - now <= timedelta(hours=PREGAME_HOURS) else "midweek")
        try:
            roster = main.get_matchup_roster(game_id=m.game_id, league=league, db=db)
        except Exception as exc:  # noqa: BLE001
            log(f"  {m.away_team_abbr} @ {m.home_team_abbr}: no roster ({exc})")
            continue
        games += 1
        season = _season_of(db, league, m)
        week = m.week if league == "nfl" else (_week_of(league, season, m.game_date) if season else None)
        meta = dict(game_id=m.game_id, season=season,
                    week=week, game_date=m.game_date, kickoff_at=kickoff,
                    matchup=f"{m.away_team_abbr} @ {m.home_team_abbr}")
        latest = {}
        for s in (db.query(ProjectionSnapshot)
                  .filter(ProjectionSnapshot.league == league, ProjectionSnapshot.game_id == m.game_id,
                          ProjectionSnapshot.kind == "live")
                  .order_by(ProjectionSnapshot.generated_at)):
            latest[(s.player_id, s.market)] = s
        for p in [*roster.home_players, *roster.away_players]:
            wanted = _wanted(league, p, top_picks, main)
            if not wanted:
                continue
            player = {"id": p.id, "name": p.name, "position": p.position, "team_abbr": p.team_abbr,
                      "is_home": p.is_home, "depth_rank": p.depth_rank,
                      "opponent_id": m.away_team_id if p.is_home else m.home_team_id,
                      "opponent_abbr": m.away_team_abbr if p.is_home else m.home_team_abbr}
            for market in wanted:
                try:
                    row = _snapshot_row(db, game_meta=meta, player=player, market=market, line_for=line_for,
                                        run=this_run, model_version=version, now=now, league=league,
                                        shadow_effects=shadow_effects)
                except Exception as exc:  # noqa: BLE001 - one bad market never stops the run
                    db.rollback()
                    log(f"  {p.name} {market}: {type(exc).__name__}: {exc}")
                    continue
                if row is None:
                    continue
                row.top_pick = (int(m.game_id), str(row.player_id), str(market).upper()) in featured
                prev = latest.get((row.player_id, market))
                if prev is not None and _same(prev, row):
                    skipped += 1
                    continue
                db.add(row)
                written += 1
        db.commit()
    log(f"[{league}] snapshots: {written} written, {skipped} unchanged, {games} games")
    return {"written": written, "unchanged": skipped, "games": games}


# --- actuals -------------------------------------------------------------------------------

def actual_value(row, market: str) -> Optional[float]:
    from football.projection_engine import NFL_COMPOSITE_STATS, NFL_RATE_STATS, NFL_VALID_PLAYER_STATS
    if market == "ANYTIME_TD":
        return float((row.rushing_tds or 0) + (row.receiving_tds or 0))
    if market in NFL_COMPOSITE_STATS:
        return float(sum(w * (getattr(row, c, 0) or 0) for c, w in NFL_COMPOSITE_STATS[market].items()))
    if market in NFL_RATE_STATS:
        num, den, scale = NFL_RATE_STATS[market][:3]
        d = getattr(row, den, 0) or 0
        return round((getattr(row, num, 0) or 0) / d * scale, 2) if d else None
    col = NFL_VALID_PLAYER_STATS.get(market)
    return float(getattr(row, col) or 0) if col else None


def _played(row) -> bool:
    if row is None:
        return False
    if row.offense_snaps:
        return True
    return any(getattr(row, c, 0) for c in ("pass_attempts", "rushing_attempts", "targets", "receptions"))


def _final_and_lines(db, league, gid):
    """(is the game final, {player_ref: (played, value_fn)}) for one game."""
    if league == "nfl":
        from football.models import NFLGame, NFLPlayerGameStats
        g = db.get(NFLGame, gid)
        if g is None or g.home_score is None:
            return False, {}
        rows = db.query(NFLPlayerGameStats).filter(NFLPlayerGameStats.game_id == gid)
        return True, {str(r.player_id): (_played(r), lambda m, r=r: actual_value(r, m)) for r in rows}
    if league == "nba":
        from basketball.models import Game, PlayerGameStats
        from basketball.projection_engine import stat_value
        g = db.get(Game, gid)
        if g is None or g.home_team_score is None:
            return False, {}

        def nba_value(m, r):
            return stat_value(r, m)
        rows = db.query(PlayerGameStats).filter(PlayerGameStats.game_id == gid)
        return True, {str(r.player_id): (bool(r.minutes_played), lambda m, r=r: nba_value(m, r)) for r in rows}
    from gamelines import props
    from gamelines.models import LeagueGame, LeaguePlayerGameStat
    g = db.get(LeagueGame, gid)
    if g is None or g.home_score is None:
        return False, {}
    rows = db.query(LeaguePlayerGameStat).filter(LeaguePlayerGameStat.game_id == gid).all()
    fill = lambda r: r.stats or {}  # noqa: E731
    if league == "cfb":
        # As the projection counts them (props.project): CFBD lists a player only under
        # categories he recorded something in, so a receiver's 0-catch game reads 0, not None.
        from gamelines.cfb_source import fill_zeros
        from gamelines.models import LeaguePlayer
        pos = dict(db.query(LeaguePlayer.id, LeaguePlayer.position)
                   .filter(LeaguePlayer.id.in_([r.player_id for r in rows])).all())
        fill = lambda r: fill_zeros(r.stats or {}, pos.get(r.player_id))  # noqa: E731
    return True, {str(r.player_id): (True, lambda m, r=r: props.value(props.market(league, m), fill(r)))
                  for r in rows}


def fill_actuals(db: Session, log=print, league: Optional[str] = None) -> int:
    q = db.query(ProjectionSnapshot).filter(ProjectionSnapshot.settled_at.is_(None))
    if league:
        q = q.filter(ProjectionSnapshot.league == league)
    by_game = defaultdict(list)
    for s in q.all():
        by_game[(s.league, s.game_id)].append(s)
    now, n = _utcnow(), 0
    for (lg, gid), snaps in by_game.items():
        final, lines = _final_and_lines(db, lg, gid)
        if not final:
            continue
        for s in snaps:
            played, value = lines.get(str(s.player_id), (False, None))
            if played:
                s.actual, s.dnp = value(s.market), False
            else:
                s.actual, s.dnp = None, True
            s.settled_at = now
            n += 1
    db.commit()
    log(f"Actuals: {n} snapshots settled")
    return n


# --- reconstruction ----------------------------------------------------------------------------

def reconstruct_week(db: Session, season: int, week: int, log=print) -> int:
    from core import clock
    from football import defense_vs_position as dvp
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam

    games = (db.query(NFLGame).filter(NFLGame.season == season, NFLGame.week == week,
                                      NFLGame.home_score.isnot(None)).all())
    team_ids = {t.team_abbr: t.id for t in db.query(NFLTeam)}
    now, written = _utcnow(), 0
    for g in games:
        if db.query(ProjectionSnapshot.id).filter(ProjectionSnapshot.game_id == g.id,
                                                  ProjectionSnapshot.league == "nfl",
                                                  ProjectionSnapshot.kind == "live").first():
            log(f"  {g.away_team_abbr} @ {g.home_team_abbr}: archived live, left alone")
            continue
        (db.query(ProjectionSnapshot).filter(ProjectionSnapshot.game_id == g.id, ProjectionSnapshot.league == "nfl",
                                             ProjectionSnapshot.kind == "reconstructed")
         .delete(synchronize_session=False))
        table = dvp.table(db, g.game_date)
        rows = (db.query(NFLPlayerGameStats, NFLPlayer).join(NFLPlayer, NFLPlayer.id == NFLPlayerGameStats.player_id)
                .filter(NFLPlayerGameStats.game_id == g.id).all())
        chosen = []
        for team in (g.home_team_abbr, g.away_team_abbr):
            for group, (measure, depth) in RECONSTRUCT_DEPTH.items():
                cands = []
                for st, pl in rows:
                    if (st.team_abbr or pl.team_abbr) != team or not _played(st):
                        continue
                    pos = "RB" if (pl.position or "").upper() == "FB" else (pl.position or "").upper()
                    if pos != group:
                        continue
                    latest, base = table.baseline(pl.id, g.game_date)
                    if base is None:
                        continue
                    use = base["rushing_attempts"] + base["targets"] if measure == "touches" else base[measure]
                    cands.append((use, pl, team))
                cands.sort(key=lambda c: -c[0])
                chosen += [(pl, team, i + 1) for i, (_, pl, team) in enumerate(cands[:depth])]
        meta = dict(game_id=g.id, season=g.season, week=g.week, game_date=g.game_date,
                    kickoff_at=(clock.start_utc(g.game_date, g.kickoff_time) or None),
                    matchup=f"{g.away_team_abbr} @ {g.home_team_abbr}")
        if meta["kickoff_at"] is not None:
            meta["kickoff_at"] = meta["kickoff_at"].replace(tzinfo=None)
        from core.model_version import model_version
        version = model_version("nfl")
        for pl, team, rank in chosen:
            home = team == g.home_team_abbr
            opp = g.away_team_abbr if home else g.home_team_abbr
            player = {"id": pl.id, "name": pl.display_name, "position": pl.position, "team_abbr": team,
                      "is_home": home, "depth_rank": rank, "opponent_id": team_ids.get(opp), "opponent_abbr": opp}
            group = "RB" if (pl.position or "").upper() == "FB" else (pl.position or "").upper()
            for market in ARCHIVE_MARKETS[group]:
                try:
                    row = _snapshot_row(db, game_meta=meta, player=player, market=market,
                                        line_for=lambda pid, mk, recent: (_half_point(recent), "recent"),
                                        as_of=g.game_date, kind="reconstructed", run="backfill",
                                        model_version=version, now=now)
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    log(f"  {pl.display_name} {market}: {type(exc).__name__}: {exc}")
                    continue
                if row is not None:
                    db.add(row)
                    written += 1
        db.commit()
    log(f"Reconstructed {season} week {week}: {written} projections over {len(games)} games")
    fill_actuals(db, log=log)
    return written


# --- retention (Dec 2026) -------------------------------------------------------------------
# projection_snapshots was 205 MB of a 1 GB database disk (no autoscaling) on 2 Dec, growing by
# thousands of rows a day and more since CFB and soccer joined. Past weeks and the shadow tests
# read, per (league, game, player, market), the LAST live snapshot before kickoff; the line-pull
# test the last one with a posted line; the Top Picks record the rows flagged as featured. Once a
# game is settled, every other snapshot of it is read by nothing. prune() deletes those for games
# that started more than PRUNE_AFTER_DAYS ago, and only settled ones. Measured on production on
# 2 Dec: 159,597 of 326,123 rows (~100 MB). Postgres reuses the space (autovacuum); it doesn't
# shrink the file, which is the point - the table stops growing into the disk.
PRUNE_AFTER_DAYS = 14
PRUNE_BATCH = 5000


def prune(db: Session, days: int = PRUNE_AFTER_DAYS, apply: bool = False, now=None, log=print) -> dict:
    """Delete superseded snapshots of settled, older games (a dry run unless `apply`)."""
    from sqlalchemy import func, or_
    S = ProjectionSnapshot
    now = now or _utcnow()
    started = func.coalesce(S.kickoff_at, S.generated_at)
    scope = [S.kind == "live", started < now - timedelta(days=days)]
    before_kickoff = or_(S.kickoff_at.is_(None), S.generated_at <= S.kickoff_at)

    def last_ids(*extra):
        rn = func.row_number().over(partition_by=(S.league, S.game_id, S.player_id, S.market),
                                    order_by=(S.generated_at.desc(), S.id.desc())).label("rn")
        sub = db.query(S.id.label("id"), rn).filter(*scope, before_kickoff, *extra).subquery()
        return {i for (i,) in db.query(sub.c.id).filter(sub.c.rn == 1)}

    keep = last_ids() | last_ids(S.line_source.like("posted%"))
    candidates = [i for (i,) in db.query(S.id).filter(*scope, S.settled_at.isnot(None),
                                                      or_(S.top_pick.is_(None), S.top_pick == False))]  # noqa: E712
    drop = [i for i in candidates if i not in keep]
    total = db.query(func.count(S.id)).scalar()
    deleted = 0
    if apply:
        for k in range(0, len(drop), PRUNE_BATCH):
            batch = drop[k:k + PRUNE_BATCH]
            deleted += db.query(S).filter(S.id.in_(batch)).delete(synchronize_session=False)
            db.commit()
    log(f"Prune: {total:,} rows, {len(drop):,} superseded in settled games older than {days} days"
        + (f" - deleted {deleted:,}" if apply else " (dry run: nothing deleted; --apply to delete)"))
    return {"rows": total, "prunable": len(drop), "deleted": deleted}


def main(argv=None):
    from database.db_updater import SessionLocal
    from database.schema_migrations import run_migrations
    from database.db_updater import engine

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("snapshot", "fill", "reconstruct", "prune"))
    ap.add_argument("--apply", action="store_true", help="prune: delete (default is a dry run)")
    ap.add_argument("--prune-days", type=int, default=PRUNE_AFTER_DAYS)
    ap.add_argument("--days", type=int, default=8)
    ap.add_argument("--run", choices=("midweek", "pregame"))
    ap.add_argument("--season", type=int)
    ap.add_argument("--week", type=int)
    ap.add_argument("--through", type=int, help="reconstruct weeks --week..--through")
    ap.add_argument("--leagues", default=",".join(ARCHIVE_LEAGUES),
                    help="snapshot these leagues (reconstruct is NFL only)")
    ap.add_argument("--job", choices=sorted(SNAPSHOT_JOBS), help="snapshot one SNAPSHOT_JOBS group instead of --leagues")
    ap.add_argument("--skip-fill", action="store_true",
                    help="don't settle actuals first (the workflow's other job does it)")
    args = ap.parse_args(argv)
    run_migrations(engine)
    db = SessionLocal()
    try:
        if args.action == "snapshot":
            if not args.skip_fill:
                fill_actuals(db)
            from core import leagues as _leagues
            chosen = SNAPSHOT_JOBS[args.job] if args.job else [x.strip() for x in args.leagues.split(",") if x.strip()]
            for lg in chosen:
                if not _leagues.is_live(lg):
                    continue
                try:
                    snapshot_upcoming(db, days=args.days, run=args.run, league=lg)
                except Exception as exc:  # noqa: BLE001 - one league never stops the rest
                    db.rollback()
                    print(f"::warning::[{lg}] snapshots failed: {type(exc).__name__}: {exc}")
        elif args.action == "prune":
            prune(db, days=args.prune_days, apply=args.apply)
        elif args.action == "fill":
            fill_actuals(db)
            # Play of the Day results ride the same box scores (hub/play_of_day.py).
            from hub import play_of_day
            print(f"  play of the day settled: {play_of_day.settle_pending(db)}")
        else:
            if args.season is None or args.week is None:
                ap.error("reconstruct needs --season and --week")
            for wk in range(args.week, (args.through or args.week) + 1):
                reconstruct_week(db, args.season, wk)
    finally:
        db.close()


if __name__ == "__main__":
    main()
