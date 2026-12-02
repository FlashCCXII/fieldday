"""
Home, directory and discovery endpoints (items 19-20). Registered from
main.py BEFORE the SPA catch-all, with main's own dependencies.

    GET /hub/upcoming                       games across every live sport
    GET /hub/players?league&q&team&position&injury
    GET /hub/players/{league}/{player_id}
    GET /hub/teams?league
    GET /hub/teams/{league}/{team_id}
    GET /hub/trends?league                  hot and cold vs today's lines
    GET /hub/popular?window=day|week        popular picks (public users, >= N)
    GET /hub/users?window=week|month        public users' records and plays (signed in)
"""
from typing import Optional

from fastapi import Depends, HTTPException, Query

from core import leagues
from hub import cache, directory, discovery, home


def _league(lg: str) -> str:
    lg = (lg or "").lower()
    if lg not in leagues.LEAGUES or not leagues.is_live(lg):
        raise HTTPException(400, f"Unknown league '{lg}'.")
    return lg


def register(app, get_db, get_current_user):
    # How each section rebuilds in the background when found stale (hub/cache.py).
    cache.REFRESHERS.update({
        "upcoming": lambda db, key: home.upcoming(db),
        "picks": lambda db, key: home.top_picks(db),
        "trends": lambda db, key: discovery.trends(db, key),
        "popular": lambda db, key: discovery.popular(db, key),
        "users": lambda db, key: discovery.users_board(db, key),
    })

    @app.get("/hub/upcoming")
    def hub_upcoming(db=Depends(get_db)):
        return cache.get_or_compute(db, "upcoming", "all", lambda: home.upcoming(db))

    @app.get("/hub/top-picks")
    def hub_top_picks(db=Depends(get_db)):
        return cache.get_or_compute(db, "picks", "all", lambda: home.top_picks(db))

    @app.get("/hub/play-of-the-day")
    def hub_play_of_day(db=Depends(get_db)):
        """Today's featured projection (item 23f) and its whole track record."""
        from hub import play_of_day
        # Read-only: written by hub.warm after the morning odds run (10am ET)
        # - picking scans every sport's Top Picks, too heavy for a page view.
        row = play_of_day.today(db)
        play = play_of_day.out(row) if row else None
        if play and not play.get("outcome"):
            # The pick is frozen once shown, but news isn't (item 27d): if the
            # player's status changes after, the card says so.
            from availability import status as avail
            st = avail.current(db, play["league"], [play["player_id"]]).get(str(play["player_id"]))
            play["status"] = st["label"] if st else None
            play["availability"] = avail.classify(play["status"])
        return {"play": play, "record": play_of_day.record(db),
                "generates_at": f"{play_of_day.GENERATE_HOUR}am ET"}

    @app.get("/hub/play-of-the-day/history")
    def hub_play_of_day_history(db=Depends(get_db)):
        from hub import play_of_day
        return {"plays": play_of_day.history(db), "record": play_of_day.record(db)}

    @app.get("/hub/players")
    def hub_players(league: Optional[str] = None, q: str = "", team: Optional[str] = None,
                    position: Optional[str] = None, injury: Optional[str] = None,
                    limit: int = Query(directory.LIMIT, ge=1, le=200), db=Depends(get_db)):
        if league:
            league = _league(league)
        if not league and len(q.strip()) < 2:
            raise HTTPException(400, "Pick a league or type at least two letters.")
        return directory.search_players(db, league, q, team, position, injury, limit)

    @app.get("/hub/players/{league}/{player_id}")
    def hub_player(league: str, player_id: str, db=Depends(get_db)):
        out = directory.player_detail(db, _league(league), player_id)
        if out is None:
            raise HTTPException(404, "Player not found.")
        return out

    @app.get("/hub/players/{league}/{player_id}/lines")
    def hub_player_lines(league: str, player_id: str, market: str, db=Depends(get_db)):
        return directory.line_history(db, _league(league), player_id, market)

    @app.get("/hub/teams")
    def hub_teams(league: str, db=Depends(get_db)):
        return directory.list_teams(db, _league(league))

    @app.get("/hub/teams/{league}/{team_id}")
    def hub_team(league: str, team_id: int, db=Depends(get_db)):
        out = directory.team_detail(db, _league(league), team_id)
        if out is None:
            raise HTTPException(404, "Team not found.")
        return out

    @app.get("/hub/trends")
    def hub_trends(league: str = "all", db=Depends(get_db)):
        if league == "all":
            # Every league with prop lines, each from its own cached entry.
            parts = []
            for lg in discovery.TREND_LEAGUES:
                if not leagues.is_live(lg):
                    continue
                try:
                    parts.append(cache.get_or_compute(db, "trends", lg, lambda lg=lg: discovery.trends(db, lg)))
                except Exception:  # noqa: BLE001 - one league never empties the board
                    db.rollback()
            items = sorted((i for p in parts for i in p.get("items") or []),
                           key=lambda t: (-max(t["overs"], t["unders"]) / t["games"], -t["streak"]["length"]))
            out = {"league": "all", "items": items, "definition": discovery.DEFINITION,
                   "leagues": sorted({i["league"] for i in items})}
            # Say WHY it's empty: with no posted lines anywhere there's nothing
            # to compare against (usually the odds quota), not "no extremes".
            if not items and parts and all(p.get("note") for p in parts):
                out["note"] = "No posted lines are loaded right now, so there's nothing to compare against yet."
            return out
        lg = _league(league)
        return cache.get_or_compute(db, "trends", lg, lambda: discovery.trends(db, lg))

    @app.get("/hub/popular")
    def hub_popular(window: str = Query("week", pattern="^(day|week)$"), db=Depends(get_db)):
        return cache.get_or_compute(db, "popular", window, lambda: discovery.popular(db, window))

    @app.get("/hub/users")
    def hub_users(window: str = Query("week", pattern="^(week|month)$"), db=Depends(get_db),
                  current_user=Depends(get_current_user)):
        return cache.get_or_compute(db, "users", window, lambda: discovery.users_board(db, window))
