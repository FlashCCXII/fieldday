"""
Discovery boards (item 20): player trends, popular picks, public users' plays.

TRENDS - hot and cold over the last 10
  A player's last 10 games' actual values against TODAY's posted line for the
  upcoming game (not the line at the time of each game - we don't have those).
  Only (player, market) pairs with a posted line qualify: no line, no "over".
  Listed when the record is extreme (<= 2 or >= 8 of the games played, out of
  at least MIN_TREND_GAMES) or the streak is at least MIN_STREAK.
    streak    consecutive games on the same side of the line, newest first.
              A DNP SKIPS (it isn't a game the player played); a push breaks.
    context   how many of those games came with his current team and in his
              current role (starter/backup, football/roles.py) - a 9/10 half
              of it as a backup isn't a clean 9/10.
  Each trend carries the model's projection and its probability for the
  trend's side at that line, so "trend and model agree" is visible. These are
  trends, not recommendations: lines sit near 50/50, extreme records are
  partly noise and regress.

POPULAR PICKS
  Aggregate counts only, and only when at least MIN_POPULAR_USERS distinct
  users made the pick. Only users who opted into PUBLIC activity are counted
  (item 14's privacy default) - a private profile's picks never feed it, even
  anonymously. A bet placed after its game started doesn't count, and once the
  game starts the pick is locked (shown, frozen). The model's current number
  sits beside it - popular is not the same as good.

PUBLIC USERS
  Public profiles ranked on AUTO-VERIFIED results only: a slip with any leg
  settled by a manual override is left out, so a user can't fake wins.
  Soft-deleted bets still count (core/social.counts_publicly). Minimum
  MIN_USER_SLIPS decided slips in the window. Beside win rate: the average
  probability the model gave their slips (from the snapshots stored when each
  bet was placed) and actual wins minus expected wins - "wins a lot on easy
  picks" vs "beats expectation".
"""
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from core import clock
from core.top_picks import calibrated as _calibrated

MIN_TREND_GAMES = 6
TREND_WINDOW = 10
EXTREME_LOW, EXTREME_HIGH = 2, 8
MIN_STREAK = 5
# Leagues whose prop lines are fetched (odds/markets.py ODDS_MARKETS).
TREND_LEAGUES = ("nfl", "nba", "wnba", "mlb", "nhl", "cfb", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")
MIN_POPULAR_USERS = 3
MIN_USER_SLIPS = 10
RECENT_PLAYS = 5


def calibrated(pct):
    """The model's side probability, corrected like Top Picks' (core/top_picks.calibrated)."""
    c = _calibrated(pct)
    return None if c is None else round(c)


def _main():
    import main
    return main


# --- trends ----------------------------------------------------------------------------

def _record(vals, line):
    """(overs, unders, streak side, streak length, extreme?) for values newest first."""
    overs = sum(v > line for v in vals)
    unders = sum(v < line for v in vals)
    side, streak = None, 0
    for v in vals:
        s = "OVER" if v > line else "UNDER" if v < line else "PUSH"
        if s == "PUSH":
            break
        if side is None:
            side = s
        if s != side:
            break
        streak += 1
    n = len(vals)
    extreme = bool(n) and (overs >= EXTREME_HIGH or overs <= EXTREME_LOW
                           or (n < TREND_WINDOW and (overs / n >= 0.8 or overs / n <= 0.2)))
    return overs, unders, side, streak, extreme


SHORT_WINDOW = 5
HOT_SHARE = 0.8           # 8 of 10, 4 of 5


def windows(vals, line) -> dict:
    """
    Hot & Cold by window (item 26a): last 10 and last 5. Hot = at least 80%
    of the games OVER today's line; cold = at least 80% UNDER. A window only
    counts when the player has every game in it (the last 10 needs at least
    MIN_TREND_GAMES), so the sample size is always what's shown.
    """
    out = {}
    for key, n in (("last10", TREND_WINDOW), ("last5", SHORT_WINDOW)):
        part = vals[:n]
        need = MIN_TREND_GAMES if n == TREND_WINDOW else SHORT_WINDOW
        overs = sum(v > line for v in part)
        unders = sum(v < line for v in part)
        enough = len(part) >= need
        out[key] = {"games": len(part), "overs": overs, "unders": unders,
                    "hot": enough and overs >= HOT_SHARE * len(part),
                    "cold": enough and unders >= HOT_SHARE * len(part)}
    return out


def qualifies(vals, line) -> bool:
    w = windows(vals, line)
    return any(w[k]["hot"] or w[k]["cold"] for k in w)


DEFINITION = (f"Last {TREND_WINDOW} games played against today's posted line - not the line at the "
              "time of each game. A game he didn't play is skipped; a push ends a streak.")


def _posted_lines(db, league):
    from odds import lookup as odds_lookup
    from odds.models import PropLine
    posted = odds_lookup.preload(db, league)
    lines = {}
    for subject, market in db.query(PropLine.subject_ref, PropLine.market).filter(PropLine.league == league).distinct():
        got = posted(str(subject), market)
        if got:
            lines[(str(subject), market)] = got[0]
    return lines


def _trends_other(db, league: str) -> dict:
    """NBA and the league-generic sports (NHL, MLB): the engines' own last-N
    strips against today's line. No role context here (no role model yet)."""
    lines = _posted_lines(db, league)
    if not lines:
        return {"league": league, "items": [], "note": "No posted lines for this league right now.",
                "definition": DEFINITION}
    items = []
    if league == "nba":
        from basketball.models import Game, Player, Team
        from basketball.projection_engine import get_player_projection
        from basketball.rosters import current_teams
        pids = sorted({int(s) for s, _ in lines})
        names = {p.id: p.full_name for p in db.query(Player).filter(Player.id.in_(pids))}
        team_of = current_teams(db, pids)
        teams = {t.id: t for t in db.query(Team)}
        games = {g.id: g for g in db.query(Game).filter(Game.id.in_({int(l["game_ref"]) for l in lines.values()}))}
        for (pid, market), info in lines.items():
            g, tid = games.get(int(info["game_ref"])), team_of.get(int(pid))
            if g is None or tid is None:
                continue
            is_home = g.home_team_id == tid
            opp = g.away_team_id if is_home else g.home_team_id
            line = float(info["line"])
            base = get_player_projection(db, int(pid), opp, market, is_home)
            if not isinstance(base, dict) or base.get("error"):
                continue
            vals = [float(x["value"]) for x in (base.get("recent_games") or [])[:TREND_WINDOW]]
            item = _trend_item(league, pid, names.get(int(pid)), None, getattr(teams.get(tid), "abbreviation", None),
                               getattr(teams.get(tid), "color", None), market, info, vals, line,
                               f"{getattr(teams.get(g.away_team_id), 'abbreviation', '')} @ {getattr(teams.get(g.home_team_id), 'abbreviation', '')}",
                               g.id, opp, is_home, clock.iso_utc(getattr(g, "start_time", None)),
                               lambda side: get_player_projection(db, int(pid), opp, market, is_home, line, side))
            if item:
                items.append(item)
    else:
        from gamelines import props
        from gamelines.models import LeagueGame, LeaguePlayer, LeagueTeam
        players = {p.id: p for p in db.query(LeaguePlayer).filter(LeaguePlayer.id.in_({int(s) for s, _ in lines}))}
        teams = {t.id: t for t in db.query(LeagueTeam).filter(LeagueTeam.league == league)}
        games = {g.id: g for g in db.query(LeagueGame).filter(LeagueGame.id.in_({int(l["game_ref"]) for l in lines.values()}))}
        for (pid, market), info in lines.items():
            p, g = players.get(int(pid)), games.get(int(info["game_ref"]))
            if p is None or g is None or p.team_id not in (g.home_team_id, g.away_team_id):
                continue
            is_home = g.home_team_id == p.team_id
            opp = g.away_team_id if is_home else g.home_team_id
            line = float(info["line"])
            proj = props.project(db, league, p.id, market, opp)
            if proj is None:
                continue
            vals = [float(x["value"]) for x in (proj.get("recent_games") or [])[:TREND_WINDOW]]
            t = teams.get(p.team_id)
            item = _trend_item(league, p.id, p.name, p.position, getattr(t, "abbr", None), getattr(t, "color", None),
                               market, info, vals, line,
                               f"{getattr(teams.get(g.away_team_id), 'abbr', '')} @ {getattr(teams.get(g.home_team_id), 'abbr', '')}",
                               g.id, opp, is_home, clock.iso_utc(g.start_time),
                               lambda side: props.price(db, league, p.id, market, opp, line, side))
            if item:
                items.append(item)
    items.sort(key=lambda t: (-max(t["overs"], t["unders"]) / t["games"], -t["streak"]["length"], t["player_name"] or ""))
    return {"league": league, "items": items, "definition": DEFINITION,
            "rules": {"min_games": MIN_TREND_GAMES, "extreme": [EXTREME_LOW, EXTREME_HIGH], "min_streak": MIN_STREAK}}


def _trend_item(league, pid, name, position, team_abbr, team_color, market, info, vals, line, matchup,
                game_id, opp, is_home, start_at, price):
    if len(vals) < MIN_TREND_GAMES:
        return None
    overs, unders, side, streak, extreme = _record(vals, line)
    if not (extreme or streak >= MIN_STREAK or qualifies(vals, line)):
        return None
    trend_side = "OVER" if overs >= unders else "UNDER"
    model, p_side = None, None
    try:
        r = price(trend_side)
        get = (lambda k: r.get(k)) if isinstance(r, dict) else (lambda k: getattr(r, k, None))
        model = get("projected_stat")
        lk = get("likelihood")
        p_side = (lk.get("percentage") if isinstance(lk, dict) else getattr(lk, "percentage", None)) if lk else None
        p_side = calibrated(p_side)
    except Exception:  # noqa: BLE001
        pass
    model_side = None if model is None else ("OVER" if model > line else "UNDER")
    return {"league": league, "player_id": pid, "player_name": name, "position": position,
            "team_abbr": team_abbr, "team_color": team_color, "market": market, "line": line,
            "book": info.get("book_name"), "games": len(vals), "overs": overs, "unders": unders,
            "side": trend_side, "streak": {"side": side, "length": streak}, "values": vals,
            "windows": windows(vals, line),
            # No role model outside the NFL: say so rather than claim "clean".
            "context": {"current_team_games": None, "current_role_games": None, "clean": None, "role": None},
            "projection": model, "p_side": p_side,
            "agrees": None if model_side is None else model_side == trend_side,
            "game_id": game_id, "matchup": matchup, "opponent_id": opp, "is_home": is_home, "start_at": start_at}


def trends(db, league: str = "nfl") -> dict:
    """Hot & Cold for one league, minus players back from an absence (core/experience.drop_returning_trends)."""
    from core import experience
    out = _trends_nfl(db) if league == "nfl" else _trends_other(db, league)
    out["items"] = experience.drop_returning_trends(db, league, out["items"])
    return out


def _trends_nfl(db, league: str = "nfl") -> dict:
    from football import roles
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats as S, NFLTeam
    from football.projection_engine import NFL_VALID_PLAYER_STATS, get_nfl_player_projection
    from odds import lookup as odds_lookup
    from odds.models import PropLine

    posted = odds_lookup.preload(db, "nfl")
    pairs = {(str(s), m) for s, m in db.query(PropLine.subject_ref, PropLine.market).filter(PropLine.league == "nfl").distinct()}
    lines = {}
    for subject, market in pairs:
        got = posted(subject, market)
        if got and market in NFL_VALID_PLAYER_STATS:
            lines[(subject, market)] = got[0]
    if not lines:
        return {"league": league, "items": [], "note": "No posted lines right now."}

    pids = sorted({s for s, _ in lines})
    players = {p.id: p for p in db.query(NFLPlayer).filter(NFLPlayer.id.in_(pids))}
    teams = {t.team_abbr: t for t in db.query(NFLTeam)}
    games = {g.id: g for g in db.query(NFLGame).filter(NFLGame.id.in_({int(l["game_ref"]) for l in lines.values()}))}
    today = clock.sports_today()
    rows = (db.query(S, NFLGame.game_date).join(NFLGame, S.game_id == NFLGame.id)
            .filter(S.player_id.in_(pids), NFLGame.game_date < today, NFLGame.home_score.isnot(None),
                    NFLGame.game_date >= today - timedelta(days=500))
            .order_by(NFLGame.game_date.desc()).all())
    history = defaultdict(list)
    for st, d in rows:
        played = bool(st.offense_snaps) or any(getattr(st, c, 0) for c in ("pass_attempts", "rushing_attempts", "targets"))
        if played and len(history[st.player_id]) < TREND_WINDOW:
            history[st.player_id].append((st, d))

    items = []
    for (pid, market), line_info in lines.items():
        p, hist = players.get(pid), history.get(pid, [])
        if p is None or len(hist) < MIN_TREND_GAMES:
            continue
        col = NFL_VALID_PLAYER_STATS[market]
        line = float(line_info["line"])
        vals = [float(getattr(st, col) or 0) for st, _ in hist]
        overs = sum(v > line for v in vals)
        unders = sum(v < line for v in vals)
        side, streak = None, 0
        for v in vals:
            s = "OVER" if v > line else "UNDER" if v < line else "PUSH"
            if s == "PUSH":
                break
            if side is None:
                side = s
            if s != side:
                break
            streak += 1
        n = len(vals)
        extreme = overs >= EXTREME_HIGH or overs <= EXTREME_LOW or (n < TREND_WINDOW and overs / n >= 0.8) \
            or (n < TREND_WINDOW and overs / n <= 0.2)
        if not (extreme or streak >= MIN_STREAK or qualifies(vals, line)):
            continue
        trend_side = "OVER" if overs >= unders else "UNDER"
        position = roles.position_of(db, pid)
        game_roles = [roles.game_role(position, st) for st, _ in hist]
        current_role = next((r for r in game_roles if r), None)
        team_now = p.team_abbr
        same_team = sum(1 for st, _ in hist if (st.team_abbr or team_now) == team_now)
        same_role = sum(1 for r in game_roles if r in (None, current_role))
        g = games.get(int(line_info["game_ref"]))
        if g is None:
            continue
        is_home = g.home_team_abbr == team_now
        opp_abbr = g.away_team_abbr if is_home else g.home_team_abbr
        opp = teams.get(opp_abbr)
        model, p_side = None, None
        try:
            proj = get_nfl_player_projection(db, pid, getattr(opp, "id", None), market, is_home, line, trend_side)
            model = getattr(proj, "projected_stat", None)
            lk = getattr(proj, "likelihood", None)
            p_side = calibrated(getattr(lk, "percentage", None) if lk is not None else None)
        except Exception:  # noqa: BLE001
            db.rollback()
        model_side = None if model is None else ("OVER" if model > line else "UNDER")
        items.append({
            "league": "nfl", "player_id": pid, "player_name": p.display_name, "position": p.position,
            "team_abbr": team_now, "team_color": (teams.get(team_now) and teams[team_now].team_color) or None,
            "market": market, "line": line, "book": line_info.get("book_name"),
            "games": n, "overs": overs, "unders": unders, "side": trend_side,
            "streak": {"side": side, "length": streak},
            "values": vals, "windows": windows(vals, line),
            "context": {"current_team_games": same_team, "current_role_games": same_role,
                        "clean": same_team == n and same_role == n, "role": current_role},
            "projection": model, "p_side": p_side,
            "agrees": None if model_side is None else model_side == trend_side,
            "game_id": g.id, "matchup": f"{g.away_team_abbr} @ {g.home_team_abbr}",
            "opponent_id": getattr(opp, "id", None), "is_home": is_home,
            "start_at": clock.iso_utc(clock.start_utc(g.game_date, g.kickoff_time)),
        })
    items.sort(key=lambda t: (-max(t["overs"], t["unders"]) / t["games"], -t["streak"]["length"], t["player_name"]))
    return {"league": league, "items": items,
            "definition": (f"Last {TREND_WINDOW} games played against today's posted line - not the line at the "
                           "time of each game. A game he didn't play is skipped; a push ends a streak."),
            "rules": {"min_games": MIN_TREND_GAMES, "extreme": [EXTREME_LOW, EXTREME_HIGH], "min_streak": MIN_STREAK}}


# --- popular picks ---------------------------------------------------------------------------

def _start_of(db, bet):
    """Kickoff (aware UTC) of the bet's game, or None."""
    m = _main()
    gid = bet.game_ref
    if not gid or not str(gid).isdigit():
        return None
    gid = int(gid)
    if bet.league == "nfl":
        from football.models import NFLGame
        g = db.get(NFLGame, gid)
        return clock.start_utc(g.game_date, g.kickoff_time) if g else None
    if bet.league == "nba":
        from basketball.models import Game
        g = db.get(Game, gid)
        t = getattr(g, "start_time", None)
    else:
        g = db.get(m.LeagueGame, gid)
        t = getattr(g, "start_time", None)
    if t is not None and t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t


def popular(db, window: str = "week", now: Optional[datetime] = None) -> dict:
    from core import social
    from core.models import Bet, User, sync_generic_refs
    m = _main()
    now = now or datetime.now(timezone.utc)
    days = 1 if window == "day" else 7
    since = now - timedelta(days=days + 1)
    public = {u.id for u in db.query(User).filter(User.visibility == "public")}
    if not public:
        return {"window": window, "items": [], "min_users": MIN_POPULAR_USERS}
    bets = db.query(Bet).filter(Bet.user_id.in_(public), Bet.created_at >= since).all()
    groups = defaultdict(list)
    starts = {}
    for b in bets:
        if not social.counts_publicly(b):
            continue
        sync_generic_refs(b)
        if not (b.league and b.subject_ref and b.game_ref):
            continue
        key = (b.league, b.game_ref)
        if key not in starts:
            starts[key] = _start_of(db, b)
        start = starts[key]
        if start is None or start < now - timedelta(days=1) or start > now + timedelta(days=days):
            continue
        created = b.created_at if b.created_at.tzinfo else b.created_at.replace(tzinfo=timezone.utc)
        if created >= start:
            continue                                      # placed after kickoff: doesn't count
        direction = getattr(b.direction, "value", b.direction)
        groups[(b.league, b.subject_kind, str(b.subject_ref), b.prop_type, direction, b.game_ref)].append(b)
    items = []
    for (league, kind, subject, prop, direction, game_ref), legs in groups.items():
        users = {b.user_id for b in legs}
        if len(users) < MIN_POPULAR_USERS:
            continue
        rep = legs[0]
        line = statistics.median(b.line for b in legs)
        probe = Bet(**{c.name: getattr(rep, c.name) for c in Bet.__table__.columns if c.name not in ("id",)})
        probe.line = line
        try:
            m._snapshot_model(db, probe)
        except Exception:  # noqa: BLE001
            db.rollback()
        shown = m.serialize_bet(db, rep)
        start = starts.get((league, game_ref))
        items.append({
            "league": league, "subject_kind": kind, "subject_ref": subject, "prop_type": prop,
            "direction": direction, "line": line, "users": len(users),
            "lines": sorted({b.line for b in legs}),
            "name": shown.player_name or shown.team_name, "team_name": shown.team_name,
            "game_ref": game_ref, "start_at": clock.iso_utc(start), "locked": bool(start and start <= now),
            "model_projection": probe.model_projection, "model_p_hit": probe.model_p_hit,
            "model_agrees": None if probe.model_p_hit is None else probe.model_p_hit >= 50,
        })
    items.sort(key=lambda x: (-x["users"], x["locked"], x["name"] or ""))
    return {"window": window, "items": items[:40], "min_users": MIN_POPULAR_USERS}


# --- public users and their plays -------------------------------------------------------------

def users_board(db, window: str = "week", today: Optional[date] = None) -> dict:
    from core import slips as slip_rules, social
    from core.models import Bet, User
    m = _main()
    today = today or clock.sports_today()
    start = social.week_bounds(today)[0] if window == "week" else today - timedelta(days=30)
    out = []
    for u in db.query(User).filter(User.visibility == "public", User.username.isnot(None)):
        bets = db.query(Bet).filter(Bet.user_id == u.id).all()
        dates = social._game_dates(db, bets)
        groups = defaultdict(list)
        for b in bets:
            if social.counts_publicly(b):
                groups[b.slip_id or f"single-{b.id}"].append(b)
        decided, recent = [], []
        for key, legs in groups.items():
            result = slip_rules.slip_result([social._status(b) for b in legs])
            placed = max((b.created_at for b in legs if b.created_at), default=None)
            recent.append((placed, legs, result))
            if result == "PENDING":
                continue
            if any(b.settled_by == "manual" for b in legs):
                continue                                   # integrity: auto-verified only
            day = social.decided_day(legs, result, dates)
            if day is None or day < start:
                continue
            ps = [b.model_p_hit for b in legs]
            prob = None
            if all(p is not None for p in ps):
                prob = 1.0
                for p in ps:
                    prob *= p / 100
            decided.append({"result": result, "day": day,
                            "settled_at": max((b.settled_at for b in legs if b.settled_at), default=None),
                            "prob": prob})
        decided.sort(key=lambda s: (s["day"], str(s["settled_at"] or "")))
        won = sum(s["result"] == "WON" for s in decided)
        lost = sum(s["result"] == "LOST" for s in decided)
        if won + lost < MIN_USER_SLIPS:
            continue
        judged = [s for s in decided if s["result"] in ("WON", "LOST") and s["prob"] is not None]
        expected = sum(s["prob"] for s in judged)
        actual = sum(s["result"] == "WON" for s in judged)
        streak = social.current_streak(decided)
        recent.sort(key=lambda r: str(r[0] or ""), reverse=True)
        plays = []
        for placed, legs, result in recent[:RECENT_PLAYS]:
            plays.append({"result": result, "placed_at": placed.isoformat() if placed else None,
                          # Full bet rows: the Copy flow (CopyLineup -> /copy-check) needs them.
                          "legs": [{**m.serialize_bet(db, b).model_dump(mode="json"),
                                    "model_p_hit": b.model_p_hit} for b in legs]})
        out.append({
            "username": u.username,
            "avatar_url": f"/avatars/{u.username}?v={u.avatar_version or 0}" if u.avatar else None,
            "won": won, "lost": lost, "win_rate": round(100 * won / (won + lost)),
            "streak": streak,
            "avg_probability": round(100 * expected / len(judged)) if judged else None,
            "vs_expected": round(actual - expected, 1) if judged else None, "judged": len(judged),
            "plays": plays,
        })
    out.sort(key=lambda r: (-(r["streak"]["length"] if r["streak"]["kind"] == "W" else 0), -r["win_rate"], r["username"]))
    return {"window": window, "since": start.isoformat(), "min_slips": MIN_USER_SLIPS, "users": out[:30],
            "disclaimer": "Past results don't predict future ones. Ranked on automatically settled results only."}
