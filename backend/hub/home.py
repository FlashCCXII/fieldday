"""Home page: upcoming games across every live sport (item 19)."""
from datetime import datetime, timedelta, timezone

from core import leagues

PER_LEAGUE = 12
DAYS = 7


# The whole merged list: Home previews a balanced handful, the Picks page
# "All sports" tab shows and filters all of it.
PICKS_LIMIT = 150


def board_order(p: dict):
    """Posted-line picks first (core/top_picks.select), then by chance, then by gap."""
    from core import top_picks as tp
    return (not tp.posted(p), -(p.get("probability") or 0), -abs(p.get("gap_sds") or 0))


def top_picks(db, limit: int = PICKS_LIMIT) -> dict:
    """
    The strongest picks across EVERY sport with player props, by the model's
    probability - each league's own Top Picks (same rules and caps), merged.
    The Picks page is where they're filtered by sport.
    """
    import main
    from core import heavy
    out, sports, waiting = [], [], []
    for lg in leagues.live():
        if not lg.has_player_markets:
            continue
        try:
            # A slot per league (a no-op inside an outer one): a background rebuild
            # lets game pages in between leagues instead of holding the slot ~45 s.
            with heavy.slot():
                res = main.get_top_picks(league=lg.id, days=8, limit=25, game_id=None, db=db, with_waiting=True)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            print(f"⚠️  home picks {lg.id}: {type(exc).__name__}: {exc}")
            continue
        picks = res["picks"]
        if picks:
            sports.append(lg.id)
        out += [p.model_dump(mode="json") for p in picks]
        waiting += [p.model_dump(mode="json") for p in res["waiting"]]
    out.sort(key=board_order)
    waiting.sort(key=board_order)
    # "waiting": strong picks held back because the player's status isn't
    # settled (item 27d) - shown as "Waiting on news", never in `picks`, so
    # Playbook and Play of the Day (which read `picks`) can't use them.
    return {"picks": out[:limit], "leagues": sports, "waiting": waiting[:40]}


# A game this long past kickoff with no score has finished; it's waiting on
# the results refresh ("Result pending"), not something to bet.
FINISHED_AFTER = timedelta(hours=4)
# Pending games only fill in when there are fewer real upcoming ones than this.
MIN_UPCOMING = 8


def _awaiting_result(g: dict, now: datetime, today) -> bool:
    if g.get("start_at"):
        start = datetime.fromisoformat(g["start_at"].replace("Z", "+00:00"))
        return now - start > FINISHED_AFTER
    return bool(g.get("game_date")) and str(g["game_date"]) < today.isoformat()


def upcoming(db, days: int = DAYS) -> dict:
    """
    Games still to play (and ones in progress) across every sport. Finished
    games still waiting on their result are left out - unless there are so
    few upcoming games that the section would be nearly empty, when the most
    recent of them fill in.
    """
    import main
    from core import clock
    now, today = datetime.now(timezone.utc), clock.sports_today()
    out, pending, errors = [], [], []
    for lg in leagues.live():
        try:
            games = main.get_schedule(league=lg.id, days=days, db=db)
        except Exception as exc:  # noqa: BLE001 - one league never empties the section
            db.rollback()
            errors.append(lg.id)
            print(f"⚠️  home upcoming {lg.id}: {type(exc).__name__}: {exc}")
            continue
        live = []
        for g in games:
            if g.is_final:
                continue
            row = {**g.model_dump(mode="json"), "sport": lg.sport, "league_name": lg.short_name}
            (pending if _awaiting_result(row, now, today) else live).append(row)
        out += live[:PER_LEAGUE]
    if len(out) < MIN_UPCOMING and pending:
        pending.sort(key=lambda g: g.get("start_at") or str(g.get("game_date")), reverse=True)
        out += pending[:MIN_UPCOMING - len(out)]
    out.sort(key=lambda g: (g.get("start_at") or f"{g.get('game_date')}T99", g["league"]))
    present = {g["league"] for g in out}
    # Registry order (NFL, NBA, MLB, NHL, CFB, soccer) - the sport tiles' order.
    return {"games": out, "leagues": [lg.id for lg in leagues.live() if lg.id in present], "unavailable": errors}
