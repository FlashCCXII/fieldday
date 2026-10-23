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
