"""Home page: upcoming games across every live sport (item 19)."""
from core import leagues

PER_LEAGUE = 12
DAYS = 7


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
    return {"games": out, "leagues": sorted({g["league"] for g in out}), "unavailable": errors}
