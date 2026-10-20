"""
Current NBA rosters from ESPN (team, position) onto basketball_players.

    python database/nba_rosters.py            # run by the daily nba:results job

Why: an NBA roster used to be "who played for this team in the last three
weeks" (box scores are the only team record in hoopR). On opening night
that's nobody - every game showed empty rosters - and after an offseason
trade a player stayed on his old team until he played for the new one.

Player and team ids are ESPN's in both hoopR and this feed, so rows line up.
New players (rookies, two-ways) are added. When EVERY team's roster loaded,
players on none have their team cleared; a partial refresh changes nothing
for the teams that failed.
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gamelines.espn_source import ESPNClient  # noqa: E402

NBA_BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
FRANCHISE_MAX_ID = 30          # ESPN's 30 NBA clubs; higher ids are All-Star/exhibition sides


def refresh(db, client=None, log=print) -> dict:
    from basketball.models import Player, Team
    client = client or ESPNClient(base=NBA_BASE)
    now = datetime.now(timezone.utc)
    ours = {t.id for t in db.query(Team.id).filter(Team.id <= FRANCHISE_MAX_ID)}
    data = client.get("/teams") or {}
    teams = [t["team"] for s in data.get("sports") or [] for lg in s.get("leagues") or [] for t in lg.get("teams") or []]
    rostered, failed, added = set(), [], 0
    for t in teams:
        tid = int(t["id"])
        if tid not in ours:
            log(f"  skipping unknown team {t.get('abbreviation')} ({tid})")
            continue
        try:
            r = client.get(f"/teams/{tid}/roster")
        except Exception as exc:  # noqa: BLE001 - one club never stops the rest
            failed.append(t.get("abbreviation"))
            log(f"  roster {t.get('abbreviation')}: {type(exc).__name__}: {exc}")
            continue
        for a in (r or {}).get("athletes") or []:
            pid = int(a["id"])
            p = db.get(Player, pid)
            if p is None:
                p = Player(id=pid, full_name=a.get("fullName") or a.get("displayName") or str(pid),
                           first_name=a.get("firstName"), last_name=a.get("lastName"))
                db.add(p)
                added += 1
            p.team_id = tid
            p.position = (a.get("position") or {}).get("abbreviation") or p.position
            p.roster_updated_at = now
            rostered.add(pid)
    db.commit()
    cleared = 0
    if rostered and not failed:
        for p in db.query(Player).filter(Player.team_id.isnot(None), ~Player.id.in_(rostered)):
            p.team_id = None
            cleared += 1
        db.commit()
    log(f"  NBA rosters: {len(rostered)} players on {len(teams) - len(failed)} teams; "
        f"{added} new, {cleared} no longer rostered" + (f"; FAILED: {', '.join(failed)}" if failed else ""))
    return {"rostered": len(rostered), "added": added, "cleared": cleared, "failed": failed}


def main():
    from database.db_updater import SessionLocal, engine
    from database.schema_migrations import run_migrations
    run_migrations(engine)
    db = SessionLocal()
    try:
        out = refresh(db)
    finally:
        db.close()
    if not out["rostered"]:
        raise SystemExit("No NBA roster rows loaded - ESPN unreachable or its format changed.")


if __name__ == "__main__":
    main()
