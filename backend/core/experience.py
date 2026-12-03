"""
Games played per player: the minimum-games rule for Top Picks, Play of the
Day and Playbook.

Early in a season the Top Picks pool fills with rookies and new call-ups:
one or two games of data, so a "recent average" that is one box score and a
chance that looks confident only because the sample is tiny. Counting every
game we hold for the player (all seasons, not just this one) separates a
rookie with 2 games from a veteran on game 2 of a new season.

NBA counts games with minutes played; NFL and the gamelines sports count
games with a stat line. One grouped query per league in the pool.
"""
from collections import defaultdict

from sqlalchemy import func


def _counts(db, league: str, ids: list) -> dict:
    from core import leagues
    if not ids:
        return {}
    if league == "nba":
        from basketball.models import PlayerGameStats as S
        q = (db.query(S.player_id, func.count(S.id))
             .filter(S.player_id.in_([int(i) for i in ids]), S.minutes_played > 0)
             .group_by(S.player_id))
    elif league == "nfl":
        from football.models import NFLPlayerGameStats as S
        q = (db.query(S.player_id, func.count(S.id))
             .filter(S.player_id.in_([str(i) for i in ids])).group_by(S.player_id))
    elif league in leagues.LEAGUES and leagues.get(league).storage == "gamelines":
        from gamelines.models import LeaguePlayerGameStat as S
        q = (db.query(S.player_id, func.count(S.id))
             .filter(S.league == league, S.player_id.in_([int(i) for i in ids]))
             .group_by(S.player_id))
    else:
        return None                      # a sport we can't count: unknown, not zero
    return {str(pid): int(n) for pid, n in q.all()}


MIN_GAMES = 5     # env TOP_PICKS_MIN_GAMES overrides; 0 turns the rule off


def min_games() -> int:
    import os
    try:
        return max(0, int(os.getenv("TOP_PICKS_MIN_GAMES", str(MIN_GAMES))))
    except ValueError:
        return MIN_GAMES


def drop_new_players(db, league: str, candidates: list) -> list:
    """
    Top Picks candidates (top_picks.Candidate) minus players with fewer than
    min_games() games in our data. Play of the Day and Playbook read the Top
    Picks pool, so they inherit it. If the count fails, nothing is dropped.
    """
    need = min_games()
    if not need or not candidates:
        return candidates
    try:
        n = _counts(db, league, list({c.player_id for c in candidates}))
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️  top picks games-played {league}: {type(exc).__name__}: {exc}")
        return candidates
    if n is None:
        return candidates
    return [c for c in candidates if n.get(str(c.player_id), 0) >= need]


def annotate(db, pool: list) -> list:
    """Copy of the pool with `games_played` on each pick (None if unknown)."""
    by_league = defaultdict(set)
    for p in pool:
        by_league[p["league"]].add(p["player_id"])
    counts = {}
    for lg, ids in by_league.items():
        try:
            counts[lg] = _counts(db, lg, list(ids))
        except Exception as exc:  # noqa: BLE001 - never block a slip on this
            print(f"⚠️  playbook games-played {lg}: {type(exc).__name__}: {exc}")
            counts[lg] = None
    out = []
    for p in pool:
        c = counts.get(p["league"])
        out.append({**p, "games_played": None if c is None else c.get(str(p["player_id"]), 0)})
    return out


# --- returning from an absence (Dec 2026) -------------------------------------
# A player who missed his team's last RETURN_GAMES completed games is coming
# back from an injury, a suspension or a lost role, and the model projects him
# from the games he last played. Maxime Raynaud (Dec 2026): no games this
# season after a knee injury, projected from last April at starter minutes,
# and the #1 all-sports pick at 81% over a rebounds line the books set at 4.5
# against our 8. The books price his return; we can't, so he isn't featured
# until he's played once. Counted in the TEAM's games, not days, so a bowl
# gap or a winter break doesn't catch everyone; and by date, not team row, so
# a player traded mid-season (who played for his old team) isn't caught.
RETURN_GAMES = 3
RETURN_LOOKBACK_DAYS = 400     # bounds the team-games read; covers an off-season


def _returning_inputs(db, league: str, picks: list):
    """({player: last date played}, {team key: completed game dates, newest first}, [team key per pick])."""
    from datetime import timedelta
    from sqlalchemy import desc, or_
    from core import clock, leagues
    since = clock.sports_today() - timedelta(days=RETURN_LOOKBACK_DAYS)
    ids = list({p.player_id for p in picks})
    if league == "nba":
        from basketball.models import Game as G, PlayerGameStats as S
        last = dict(db.query(S.player_id, func.max(G.game_date)).join(G, G.id == S.game_id)
                    .filter(S.player_id.in_([int(i) for i in ids]), S.minutes_played > 0,
                            G.home_team_score.isnot(None)).group_by(S.player_id).all())
        games = {g.id: g for g in db.query(G.id, G.home_team_id, G.away_team_id)
                 .filter(G.id.in_([int(p.game_id) for p in picks]))}
        keys = [(games[int(p.game_id)].home_team_id if p.is_home else games[int(p.game_id)].away_team_id)
                if int(p.game_id) in games else None for p in picks]
        rows = (db.query(G.home_team_id, G.away_team_id, G.game_date)
                .filter(or_(G.home_team_id.in_(set(keys) - {None}), G.away_team_id.in_(set(keys) - {None})),
                        G.home_team_score.isnot(None), G.game_date >= since).order_by(desc(G.game_date)).all())
    elif league == "nfl":
        from football.models import NFLGame as G, NFLPlayerGameStats as S
        last = dict(db.query(S.player_id, func.max(G.game_date)).join(G, G.id == S.game_id)
                    .filter(S.player_id.in_([str(i) for i in ids]), G.home_score.isnot(None))
                    .group_by(S.player_id).all())
        keys = [p.team_abbr for p in picks]
        rows = (db.query(G.home_team_abbr, G.away_team_abbr, G.game_date)
                .filter(or_(G.home_team_abbr.in_(set(keys) - {None}), G.away_team_abbr.in_(set(keys) - {None})),
                        G.home_score.isnot(None), G.game_date >= since).order_by(desc(G.game_date)).all())
    elif league in leagues.LEAGUES and leagues.get(league).storage == "gamelines":
        from gamelines.models import LeagueGame as G, LeaguePlayerGameStat as S
        from gamelines.soccer_identity import club_team_ids, stat_leagues
        comps = stat_leagues(league)
        last = dict(db.query(S.player_id, func.max(G.game_date)).join(G, G.id == S.game_id)
                    .filter(S.league.in_(comps), S.player_id.in_([int(i) for i in ids]), G.home_score.isnot(None))
                    .group_by(S.player_id).all())
        games = {g.id: g for g in db.query(G.id, G.home_team_id, G.away_team_id)
                 .filter(G.id.in_([int(p.game_id) for p in picks]))}
        keys = []
        for p in picks:
            g = games.get(int(p.game_id))
            keys.append(None if g is None else club_team_ids(db, league, g.home_team_id if p.is_home else g.away_team_id))
        clubs = {t for k in keys if k for t in k}
        rows = (db.query(G.home_team_id, G.away_team_id, G.game_date)
                .filter(G.league.in_(comps), or_(G.home_team_id.in_(clubs), G.away_team_id.in_(clubs)),
                        G.home_score.isnot(None), G.game_date >= since).order_by(desc(G.game_date)).all())
        dates = defaultdict(list)
        for home, away, d in rows:
            for k in {k for k in keys if k and (home in k or away in k)}:
                dates[k].append(d)
        return {str(k): v for k, v in last.items()}, dates, keys
    else:
        return None, None, None
    dates = defaultdict(list)
    for home, away, d in rows:
        dates[home].append(d)
        if away != home:
            dates[away].append(d)
    return {str(k): v for k, v in last.items()}, dates, keys


def _missed(db, league: str, picks: list):
    """Per pick: True if he missed his team's last RETURN_GAMES completed games. None if we can't tell."""
    last, team_dates, keys = _returning_inputs(db, league, picks)
    if last is None:
        return None
    flags = []
    for p, key in zip(picks, keys):
        before = [d for d in team_dates.get(key, []) if p.game_date is None or d < p.game_date]
        if len(before) < RETURN_GAMES:
            flags.append(False)              # too few team games to tell (a new league or team)
            continue
        played = last.get(str(p.player_id))
        flags.append(not (played is not None and played >= before[RETURN_GAMES - 1]))
    return flags


def drop_returning(db, league: str, candidates: list) -> list:
    """Top Picks candidates minus players who missed their team's last RETURN_GAMES games. If the read fails, nothing is dropped."""
    if not candidates:
        return candidates
    try:
        flags = _missed(db, league, [c.pick for c in candidates])
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️  top picks returning players {league}: {type(exc).__name__}: {exc}")
        return candidates
    if flags is None:
        return candidates
    return [c for c, gone in zip(candidates, flags) if not gone]


def drop_returning_trends(db, league: str, items: list) -> list:
    """
    Hot & Cold lines (hub/discovery) minus players who missed their team's last
    RETURN_GAMES games. Their "last 10" are from before the absence: Maxime
    Raynaud (Dec 2026, no games this season) showed 10 of 10 over 4.5 rebounds
    from last April, and Aday Mara (last played 20 Nov) 10 of 10 over 8.5
    points. A streak from before an injury says nothing about today's line.
    If the read fails, nothing is dropped.
    """
    from types import SimpleNamespace
    rows = [it for it in items if it.get("game_id") is not None]
    if not rows:
        return items
    picks = [SimpleNamespace(player_id=it["player_id"], game_id=it["game_id"], is_home=bool(it.get("is_home")),
                             team_abbr=it.get("team_abbr"), game_date=None) for it in rows]
    try:
        flags = _missed(db, league, picks)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        print(f"⚠️  hot & cold returning players {league}: {type(exc).__name__}: {exc}")
        return items
    if flags is None:
        return items
    gone = {id(it) for it, f in zip(rows, flags) if f}
    return [it for it in items if id(it) not in gone]
