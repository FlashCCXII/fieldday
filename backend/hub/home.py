"""Home page: upcoming games across every live sport (item 19)."""
from core import leagues

PER_LEAGUE = 12
DAYS = 7


# The whole merged list: Home previews a balanced handful, the Picks page
# "All sports" tab shows and filters all of it.
PICKS_LIMIT = 150


def top_picks(db, limit: int = PICKS_LIMIT) -> dict:
    """
    The strongest picks across EVERY sport with player props, by the model's
    probability - each league's own Top Picks (same rules and caps), merged.
    The Picks page is where they're filtered by sport.
    """
    import main
    out, sports = [], []
    for lg in leagues.live():
        if not lg.has_player_markets:
            continue
        try:
            picks = main.get_top_picks(league=lg.id, days=8, limit=25, game_id=None, db=db)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            print(f"⚠️  home picks {lg.id}: {type(exc).__name__}: {exc}")
            continue
        if picks:
            sports.append(lg.id)
        out += [p.model_dump(mode="json") for p in picks]
    out.sort(key=lambda p: (-(p.get("probability") or 0), -abs(p.get("gap_sds") or 0)))
    return {"picks": out[:limit], "leagues": sports}


def upcoming(db, days: int = DAYS) -> dict:
    import main
    out = []
    errors = []
    for lg in leagues.live():
        try:
            games = main.get_schedule(league=lg.id, days=days, db=db)
        except Exception as exc:  # noqa: BLE001 - one league never empties the section
            db.rollback()
            errors.append(lg.id)
            print(f"⚠️  home upcoming {lg.id}: {type(exc).__name__}: {exc}")
            continue
        games = [g for g in games if not g.is_final][:PER_LEAGUE]
        for g in games:
            out.append({**g.model_dump(mode="json"), "sport": lg.sport, "league_name": lg.short_name})
    out.sort(key=lambda g: (g.get("start_at") or f"{g.get('game_date')}T99", g["league"]))
    present = {g["league"] for g in out}
    # Registry order (NFL, NBA, MLB, NHL, CFB, soccer) - the sport tiles' order.
    return {"games": out, "leagues": [lg.id for lg in leagues.live() if lg.id in present], "unavailable": errors}
