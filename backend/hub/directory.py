"""
Players and Teams (item 19): a searchable directory across sports, and the
data behind /players/:league/:id and /teams/:league/:id.

Everything here REUSES the league engines - schedule, matchup roster,
projections, defence context - so a player page and the matchup overlay can
never disagree. Player ids are only unique within a league, which is why the
URLs carry the league.
"""
from datetime import date, timedelta
from typing import List, Optional

from sqlalchemy import desc, func, or_

from core import branding, clock, leagues

NFL_DIRECTORY_POSITIONS = ("QB", "RB", "FB", "WR", "TE", "K")
NBA_ACTIVE_DAYS = 240          # a season and an offseason: who's an NBA player now
LIMIT = 60


def _main():
    import main
    return main


def player_leagues() -> List[str]:
    return [lg.id for lg in leagues.live() if lg.has_player_markets]


# --- NFL helpers ---------------------------------------------------------------------

def _nfl_current_season(db):
    from football.models import NFLPlayer
    return db.query(func.max(NFLPlayer.roster_season)).scalar()


def _nfl_injuries(db, player_ids) -> dict:
    """{player_id: status} for each player's team's NEXT game week, with the
    same carry-forward rule the matchup roster uses."""
    from football.models import NFLGame, NFLInjury, NFLPlayer
    if not player_ids:
        return {}
    today = clock.sports_today()
    teams = dict(db.query(NFLPlayer.id, NFLPlayer.team_abbr).filter(NFLPlayer.id.in_(player_ids)))
    nxt = {}
    for g in (db.query(NFLGame).filter(NFLGame.game_date >= today, NFLGame.home_score.is_(None))
              .order_by(NFLGame.game_date)):
        for t in (g.home_team_abbr, g.away_team_abbr):
            nxt.setdefault(t, (g.season, g.week))
    rows = db.query(NFLInjury).filter(NFLInjury.player_id.in_(player_ids)).filter(
        NFLInjury.season.in_({s for s, _ in nxt.values()} or {-1})).all()
    by = {(r.player_id, r.week): r for r in rows}
    out = {}
    m = _main()
    for pid in player_ids:
        season_week = nxt.get(teams.get(pid))
        if not season_week:
            continue
        _, wk = season_week
        cur, prev = by.get((pid, wk)), by.get((pid, wk - 1))
        if cur and cur.report_status:
            out[pid] = cur.report_status
        elif prev and prev.report_status == "Out" and m.FULL_PRACTICE not in str(getattr(cur, "practice_status", "") or "").lower():
            out[pid] = m.CARRIED_OUT
    return out


# --- search ------------------------------------------------------------------------------

def search_players(db, league: Optional[str] = None, q: str = "", team: Optional[str] = None,
                   position: Optional[str] = None, injury: Optional[str] = None, limit: int = LIMIT) -> List[dict]:
    q = (q or "").strip()
    wanted = [league] if league else player_leagues()
    out = []
    for lg in wanted:
        if lg == "nfl":
            out += _search_nfl(db, q, team, position)
        elif lg == "nba":
            out += _search_nba(db, q, team)
        elif lg in leagues.LEAGUES and leagues.get(lg).storage == "gamelines":
            out += _search_generic(db, lg, q, team, position)
    _with_statuses(db, out)
    if injury:
        want = injury.lower()
        out = [p for p in out if (p.get("injury_status") or "healthy").lower().startswith(want)
               or (want == "out" and p.get("injury_status") in ("Out", "Out last week"))]
    out.sort(key=lambda p: (0 if q and p["name"].lower().startswith(q.lower()) else 1, p["name"]))
    return out[:limit]


def _with_statuses(db, rows):
    """Injury statuses from the live feed (item 27); NFL keeps nflverse's unless the feed is worse."""
    from availability import status as avail
    by_league = {}
    for r in rows:
        by_league.setdefault(r["league"], []).append(r)
    for lg, items in by_league.items():
        found = avail.current(db, lg, [r["id"] for r in items])
        for r in items:
            st = found.get(str(r["id"]))
            if st:
                r["injury_status"] = avail.worse(r.get("injury_status"), st["label"])


def _search_nfl(db, q, team, position):
    from football.models import NFLPlayer, NFLTeam
    from football.roster import is_current
    season = _nfl_current_season(db)
    query = db.query(NFLPlayer).filter(NFLPlayer.position.in_(NFL_DIRECTORY_POSITIONS))
    if q:
        query = query.filter(NFLPlayer.display_name.ilike(f"%{q}%"))
    if team:
        query = query.filter(NFLPlayer.team_abbr == team.upper())
    if position:
        query = query.filter(NFLPlayer.position == position.upper())
    rows = [p for p in query.limit(800) if is_current(p.roster_season, p.roster_status, season)]
    teams = {t.team_abbr: t for t in db.query(NFLTeam)}
    inj = _nfl_injuries(db, [p.id for p in rows])
    return [{"league": "nfl", "id": p.id, "name": p.display_name, "position": p.position,
             "team_abbr": p.team_abbr, "team_id": getattr(teams.get(p.team_abbr), "id", None),
             "team_name": getattr(teams.get(p.team_abbr), "team_name", None),
             "team_color": branding.nfl_team_brand(teams.get(p.team_abbr))["color"],
             "headshot_url": branding.nfl_headshot(p), "injury_status": inj.get(p.id)} for p in rows]


def _nba_latest_teams(db, player_ids=None) -> dict:
    """{player_id: team_id} from each player's most recent appearance."""
    from basketball.models import Game, PlayerGameStats as S
    since = clock.sports_today() - timedelta(days=NBA_ACTIVE_DAYS)
    q = (db.query(S.player_id, S.team_id, Game.game_date).join(Game, S.game_id == Game.id)
         .filter(Game.game_date >= since))
    if player_ids is not None:
        q = q.filter(S.player_id.in_(player_ids))
    latest = {}
    for pid, tid, d in q.order_by(Game.game_date):
        latest[pid] = tid
    return latest


def _search_nba(db, q, team):
    from basketball.models import Player, Team
    teams = {t.id: t for t in db.query(Team)}
    query = db.query(Player)
    if q:
        query = query.filter(Player.full_name.ilike(f"%{q}%"))
    # Current ESPN rosters when loaded (database/nba_rosters.py); otherwise
    # each player's latest box-score team, as before.
    rostered = db.query(Player.id).filter(Player.team_id.isnot(None)).first() is not None
    if rostered:
        query = query.filter(Player.team_id.isnot(None))
    rows = query.limit(800).all()
    latest = {p.id: p.team_id for p in rows} if rostered else _nba_latest_teams(db, [p.id for p in rows])
    out = []
    for p in rows:
        tid = latest.get(p.id)
        if tid is None:
            continue                              # not an active player
        t = teams.get(tid)
        if team and getattr(t, "abbreviation", "").upper() != team.upper():
            continue
        out.append({"league": "nba", "id": p.id, "name": p.full_name, "position": getattr(p, "position", None),
                    "team_abbr": getattr(t, "abbreviation", None), "team_id": tid,
                    "team_name": getattr(t, "full_name", None),
                    "team_color": branding.nba_team_brand(t)["color"],
                    "headshot_url": branding.nba_headshot(p.id), "injury_status": None})
    return out


def _search_generic(db, league, q, team, position):
    from gamelines.models import LeaguePlayer, LeagueTeam
    from gamelines.soccer_identity import SOCCER_LEAGUES, is_soccer, player_league
    teams = {t.id: t for t in db.query(LeagueTeam).filter(LeagueTeam.league == league)}
    if is_soccer(league):
        # One player across competitions: list him under this competition when
        # his club plays in it, shown with this competition's team row.
        by_ext = {t.ext_id: t for t in teams.values()}
        ext_of = dict(db.query(LeagueTeam.id, LeagueTeam.ext_id).filter(LeagueTeam.league.in_(SOCCER_LEAGUES)))
        teams = {tid: by_ext[ext] for tid, ext in ext_of.items() if ext in by_ext}
    query = db.query(LeaguePlayer).filter(LeaguePlayer.league == player_league(league), LeaguePlayer.team_id.isnot(None))
    if q:
        query = query.filter(LeaguePlayer.name.ilike(f"%{q}%"))
    if position:
        query = query.filter(LeaguePlayer.position == position.upper())
    out = []
    for p in query.limit(800):
        t = teams.get(p.team_id)
        if team and (getattr(t, "abbr", "") or "").upper() != team.upper():
            continue
        if is_soccer(league) and t is None:
            continue                            # his club isn't in this competition
        out.append({"league": league, "id": p.id, "name": p.name, "position": p.position,
                    "team_abbr": getattr(t, "abbr", None), "team_id": getattr(t, "id", None) or p.team_id,
                    "team_name": getattr(t, "name", None), "team_color": getattr(t, "color", None),
                    "headshot_url": p.headshot_url if branding.headshots_enabled() else None,
                    "injury_status": None})
    return out


# --- a player page --------------------------------------------------------------------------

def _next_game(db, league, team_id=None, team_abbr=None, days=21):
    """The team's next unfinished game from the league's own schedule."""
    m = _main()
    try:
        sched = m.get_schedule(league=league, days=days, db=db)
    except Exception:  # noqa: BLE001
        return None
    for g in sched:
        if g.is_final:
            continue
        if (team_id is not None and team_id in (g.home_team_id, g.away_team_id)) or \
                (team_abbr and team_abbr in (g.home_team_abbr, g.away_team_abbr)):
            return g
    return None


def player_detail(db, league: str, player_id) -> Optional[dict]:
    m = _main()
    hits = []
    if league == "nfl":
        from football.models import NFLPlayer
        p = db.get(NFLPlayer, str(player_id))
        if p is None:
            return None
        hits = [h for h in _search_nfl(db, p.display_name, p.team_abbr, None) if h["id"] == p.id]
    elif league == "nba":
        from basketball.models import Player
        p = db.get(Player, int(player_id))
        if p is None:
            return None
        hits = [h for h in _search_nba(db, p.full_name, None) if h["id"] == p.id]
    elif league in leagues.LEAGUES and leagues.get(league).storage == "gamelines":
        from gamelines.models import LeaguePlayer
        p = db.get(LeaguePlayer, int(player_id))
        from gamelines.soccer_identity import player_league
        if p is None or p.league != player_league(league):
            return None
        hits = [h for h in _search_generic(db, league, p.name, None, None) if h["id"] == p.id]
    else:
        return None
    if not hits:
        # Not on a current roster: still a page, just without a next game.
        name = getattr(p, "display_name", None) or getattr(p, "full_name", None) or getattr(p, "name", "")
        info = {"league": league, "id": player_id, "name": name, "position": getattr(p, "position", None),
                "team_abbr": None, "team_id": None, "injury_status": None, "inactive": True}
    else:
        info = hits[0]

    game = _next_game(db, league, team_id=info.get("team_id"), team_abbr=info.get("team_abbr")) \
        if info.get("team_id") or info.get("team_abbr") else None
    role, props, is_home, opponent = None, [], None, None
    if game is not None:
        is_home = (game.home_team_abbr == info.get("team_abbr")) if league == "nfl" \
            else game.home_team_id == info.get("team_id")
        opponent = {"id": game.away_team_id if is_home else game.home_team_id,
                    "abbr": game.away_team_abbr if is_home else game.home_team_abbr,
                    "name": game.away_team_name if is_home else game.home_team_name}
        try:
            roster = m.get_matchup_roster(game_id=game.game_id, league=league, db=db)
            me = next((r for r in [*roster.home_players, *roster.away_players] if str(r.id) == str(info["id"])), None)
            if me is not None:
                role = "Starter" if me.is_primary else "Reserve"
                props = list(me.props or [])
                info["injury_status"] = me.injury_status or info.get("injury_status")
            if not props:
                props = list(roster.player_props or [])
        except Exception:  # noqa: BLE001 - the page still shows without a roster
            db.rollback()
    defense = None
    if league == "nfl" and game is not None and props:
        from football.projection_engine import defense_context
        defense = defense_context(db, str(info["id"]), opponent["id"], props[0])
    return {"player": info, "role": role, "props": props, "default_market": props[0] if props else None,
            "is_home": is_home, "opponent": opponent,
            "matchup": game.model_dump(mode="json") if game is not None else None,
            "defense_context": defense}


# --- teams --------------------------------------------------------------------------------------

def list_teams(db, league: str) -> List[dict]:
    if league == "nfl":
        from football.models import NFLTeam
        recs = __import__("core.records", fromlist=["nfl"]).nfl(db, _nfl_current_season(db))
        return sorted(({"league": "nfl", "id": t.id, "abbr": t.team_abbr, "name": t.team_name,
                        "brand": branding.nfl_team_brand(t), "record": recs.get(t.team_abbr)}
                       for t in db.query(NFLTeam)), key=lambda t: t["name"] or "")
    if league == "nba":
        from basketball.models import Team
        from core import records
        recs = records.nba(db, clock.sports_today())
        return sorted(({"league": "nba", "id": t.id, "abbr": t.abbreviation, "name": t.full_name,
                        "brand": branding.nba_team_brand(t), "record": recs.get(t.id)}
                       # The 30 clubs only: hoopR also has All-Star and exhibition sides.
                       for t in db.query(Team).filter(Team.id <= 30)), key=lambda t: t["name"])
    if league in leagues.LEAGUES and leagues.get(league).storage == "gamelines":
        from gamelines.models import LeagueGame, LeagueTeam
        from gamelines import engine as gl_engine
        from core import records
        season = db.query(func.max(LeagueGame.season)).filter(LeagueGame.league == league).scalar()
        active = {tid for pair in db.query(LeagueGame.home_team_id, LeagueGame.away_team_id)
                  .filter(LeagueGame.league == league, LeagueGame.season == season) for tid in pair}
        recs = records.league(db, league, season)
        return sorted(({"league": league, "id": t.id, "abbr": t.abbr, "name": t.name,
                        "brand": gl_engine._brand(t), "record": recs.get(t.id)}
                       for t in db.query(LeagueTeam).filter(LeagueTeam.league == league) if t.id in active),
                      key=lambda t: t["name"])
    return []


def team_detail(db, league: str, team_id: int) -> Optional[dict]:
    m = _main()
    team = next((t for t in list_teams(db, league) if t["id"] == team_id), None)
    if team is None:
        return None
    games = []
    if league == "nfl":
        from football.models import NFLGame, NFLTeam
        by_abbr = {t.team_abbr: t for t in db.query(NFLTeam)}
        season = _nfl_current_season(db)
        rows = (db.query(NFLGame).filter(NFLGame.season == season,
                                         or_(NFLGame.home_team_abbr == team["abbr"], NFLGame.away_team_abbr == team["abbr"]))
                .order_by(NFLGame.game_date))
        games = [m._nfl_matchup(g, by_abbr) for g in rows]
    elif league == "nba":
        from basketball.models import Game, Team
        from core import records
        start = records.nba_season_start(clock.sports_today())
        names = {t.id: {"name": t.full_name, "abbr": t.abbreviation, "brand": branding.nba_team_brand(t)}
                 for t in db.query(Team)}
        rows = (db.query(Game).filter(Game.game_date >= start, or_(Game.home_team_id == team_id, Game.away_team_id == team_id))
                .order_by(Game.game_date))
        games = [m._nba_matchup(db, g, names) for g in rows]
    else:
        from gamelines.models import LeagueGame, LeagueTeam
        from gamelines import engine as gl_engine
        season = db.query(func.max(LeagueGame.season)).filter(LeagueGame.league == league).scalar()
        rows = (db.query(LeagueGame).filter(LeagueGame.league == league, LeagueGame.season == season,
                                            or_(LeagueGame.home_team_id == team_id, LeagueGame.away_team_id == team_id))
                .order_by(LeagueGame.game_date).all())
        teams = gl_engine._teams(db, {t for g in rows for t in (g.home_team_id, g.away_team_id)})
        games = [m.MatchupOut(**{k: v for k, v in gl_engine.matchup(g, teams).items() if k in m.MatchupOut.model_fields})
                 for g in rows]
    upcoming = [g for g in games if not g.is_final]
    nxt = upcoming[0] if upcoming else None
    roster = []
    roster_game = nxt or (games[-1] if games else None)
    has_players = leagues.get(league).has_player_markets if league in leagues.LEAGUES else False
    if roster_game is not None and has_players:
        try:
            r = m.get_matchup_roster(game_id=roster_game.game_id, league=league, db=db)
            home = (roster_game.home_team_abbr == team["abbr"]) if league == "nfl" else roster_game.home_team_id == team_id
            roster = [p.model_dump(mode="json", include={"id", "name", "position", "position_group", "is_primary",
                                                          "injury_status", "headshot_url", "team_color"})
                      for p in (r.home_players if home else r.away_players)]
        except Exception:  # noqa: BLE001
            db.rollback()
    return {"team": team, "games": [g.model_dump(mode="json") for g in games],
            "next_game": nxt.model_dump(mode="json") if nxt else None,
            "roster": roster, "defense": defense_splits(db, league, team["abbr"])}


SPLITS = [("QB", "passing_yards", "QB"), ("RB", "rushing_yards", "RB"), ("WR", "receiving_yards", "WR1"),
          ("WR", "receiving_yards", "WR2"), ("TE", "receiving_yards", "TE")]


def defense_splits(db, league: str, abbr: str) -> List[dict]:
    """What this defence allows to each position (NFL; 3d), raw rank plus the
    schedule-adjusted factor against each role."""
    if league != "nfl" or not abbr:
        return []
    from dataclasses import replace
    from football import defense_vs_position as dvp
    from football.projection_engine import DEFAULT_CONFIG
    cfg = replace(DEFAULT_CONFIG, defense_mode="position")
    out = []
    try:
        for group, stat, bucket in SPLITS:
            factor, n, _ = dvp.factor(db, abbr, bucket, stat, None, cfg)
            ctx = dvp.context(db, abbr, group, stat, None, adjusted=factor, bucket=bucket)
            if ctx is None and not n:
                continue
            out.append({"bucket": bucket, "label": dvp.BUCKET_LABEL.get(bucket, bucket), "stat": stat,
                        "stat_label": dvp.STAT_WORDS.get(stat, stat),
                        "rank": (ctx or {}).get("rank"), "of": (ctx or {}).get("of"),
                        "per_game": (ctx or {}).get("per_game"), "games": (ctx or {}).get("games"),
                        "text": (ctx or {}).get("text") if bucket != "WR2" else None,
                        "adjusted_pct": round((factor - 1) * 100) if n else None})
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        print(f"⚠️  defence splits {abbr}: {type(exc).__name__}: {exc}")
    return out


# --- line history: how a player has done against the lines -----------------------------

HISTORY_GAMES = 15


def _game_info(db, league: str, gid: int):
    """(date, "AWY @ HOM") for a game id, or None."""
    if league == "nfl":
        from football.models import NFLGame
        g = db.get(NFLGame, gid)
        return (g.game_date, f"{g.away_team_abbr} @ {g.home_team_abbr}") if g else None
    if league == "nba":
        from basketball.models import Game, Team
        g = db.get(Game, gid)
        if g is None:
            return None
        abbr = dict(db.query(Team.id, Team.abbreviation).filter(Team.id.in_([g.home_team_id, g.away_team_id])))
        return g.game_date, f"{abbr.get(g.away_team_id)} @ {abbr.get(g.home_team_id)}"
    from gamelines.models import LeagueGame, LeagueTeam
    g = db.get(LeagueGame, gid)
    if g is None:
        return None
    abbr = dict(db.query(LeagueTeam.id, LeagueTeam.abbr).filter(LeagueTeam.id.in_([g.home_team_id, g.away_team_id])))
    return g.game_date, f"{abbr.get(g.away_team_id)} @ {abbr.get(g.home_team_id)}"


def _side(actual, line):
    if actual is None or line is None:
        return None
    return "OVER" if actual > line else "UNDER" if actual < line else "PUSH"


def line_history(db, league: str, player_id, market: str, limit: int = HISTORY_GAMES) -> dict:
    """
    His recent finished games in one market against the lines: every book's
    posted line we fetched for that game, and - where no book's line was
    fetched - our own pre-game line from the projection archive, labelled
    "projected". Lines are the ones posted BEFORE that game (prop_lines keeps
    each game's last pre-game fetch); nothing here is reconstructed.
    """
    from history.archive import _final_and_lines
    from history.models import ProjectionSnapshot as S
    from history.report import _pick
    from odds import markets as mk
    from odds.models import PropLine

    pid, mkey = str(player_id), (market or "").upper()
    posted = {}
    for r in (db.query(PropLine).filter(PropLine.league == league, PropLine.subject_ref == pid,
                                        func.upper(PropLine.market) == mkey)):
        if str(r.game_ref).isdigit():
            posted.setdefault(int(r.game_ref), {})[r.book] = r.line
    ours = {}
    by_game = {}
    for s in db.query(S).filter(S.league == league, S.player_id == pid, func.upper(S.market) == mkey):
        by_game.setdefault(s.game_id, []).append(s)
    for gid, snaps in by_game.items():
        chosen = _pick(snaps)
        if chosen is not None:
            ours[gid] = chosen

    games = []
    for gid in set(posted) | set(ours):
        info = _game_info(db, league, gid)
        if info is None or info[0] is None:
            continue
        final, lines = _final_and_lines(db, league, gid)
        if not final:
            continue                                   # still to play
        played, value = lines.get(pid, (False, None))
        actual = value(market) if played else None
        snap = ours.get(gid)
        books = [{"book": b, "book_name": mk.BOOK_NAMES.get(b, b), "line": ln, "result": _side(actual, ln)}
                 for b, ln in sorted(posted.get(gid, {}).items(),
                                     key=lambda kv: (mk.BOOK_PREFERENCE.index(kv[0]) if kv[0] in mk.BOOK_PREFERENCE else 99))]
        projected = None
        if snap is not None and snap.line is not None:
            projected = {"line": snap.line, "result": _side(actual, snap.line), "projection": round(snap.projected, 1),
                         "kind": snap.kind}
        games.append({"game_id": gid, "date": info[0].isoformat(), "matchup": info[1], "actual": actual,
                      "dnp": not played, "books": books, "projected_line": projected})
    games.sort(key=lambda g: g["date"], reverse=True)
    games = games[:limit]

    summary = {}
    for g in games:
        for b in g["books"]:
            t = summary.setdefault(b["book"], {"book": b["book"], "book_name": b["book_name"], "over": 0, "under": 0, "push": 0})
            if b["result"]:
                t[b["result"].lower()] += 1
        if g["projected_line"] and not g["books"] and g["projected_line"]["result"]:
            t = summary.setdefault("projected", {"book": "projected", "book_name": "Projected line",
                                                 "over": 0, "under": 0, "push": 0})
            t[g["projected_line"]["result"].lower()] += 1
    return {"league": league, "player_id": pid, "market": mkey, "games": games, "summary": list(summary.values())}
