"""
WNBA (ESPN public API, gamelines tables): seeding from the documented shapes
(checked live 9 Oct 2026, semifinals), playoff series records, rosters,
player props, and the registry order (WNBA next to the NBA).
"""
import os
import sys
import types
from datetime import datetime, timedelta, timezone

DB = "/tmp/fieldday_wnba.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core import leagues  # noqa: E402
from core.models import User  # noqa: E402
from database import wnba_seeder  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add(User(id=1, email="t@x"))
db.commit()
NOW = datetime.now(timezone.utc)
NY = {"id": "9", "abbreviation": "NY", "displayName": "New York Liberty", "name": "Liberty", "color": "86cebc", "alternateColor": "000000"}
ATL = {"id": "20", "abbreviation": "ATL", "displayName": "Atlanta Dream", "name": "Dream", "color": "e31837", "alternateColor": "5091cc"}
TBD = {"id": "-1", "abbreviation": "TBD", "displayName": "TBD"}
iso = lambda dt: dt.strftime("%Y-%m-%dT%H:%MZ")  # noqa: E731


def ev(eid, when, home, away, stype, done=False, hs=None, as_=None, status="STATUS_FINAL"):
    st = {"name": status if done else "STATUS_SCHEDULED", "completed": done, "description": "Final" if done else "Scheduled"}
    return {"id": eid, "date": iso(when), "season": {"year": 2026, "type": stype}, "status": {"type": st},
            "competitions": [{"neutralSite": False, "notes": [{"headline": "WNBA Semifinals"}] if stype == 3 else [],
                              "competitors": [{"homeAway": "home", "score": str(hs or 0), "team": home},
                                              {"homeAway": "away", "score": str(as_ or 0), "team": away}]}]}


EVENTS = [ev(f"r{i}", NOW - timedelta(days=60 - 2 * i), NY if i % 2 else ATL, ATL if i % 2 else NY, 2, True,
             80 + i % 7, 78) for i in range(24)]
EVENTS += [ev("pre1", NOW - timedelta(days=100), NY, ATL, 1, True, 70, 60),
           ev("p1", NOW - timedelta(days=4), NY, ATL, 3, True, 90, 95),
           ev("p2", NOW - timedelta(days=2), NY, ATL, 3, True, 85, 88),
           ev("p3", NOW + timedelta(days=1), ATL, NY, 3),
           ev("p4", NOW + timedelta(days=3), ATL, NY, 3, True, status="STATUS_CANCELED"),
           ev("f1", NOW + timedelta(days=6), TBD, ATL, 3)]
KEYS = ["minutes", "points", "fieldGoalsMade-fieldGoalsAttempted", "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
        "rebounds", "assists", "steals", "blocks", "turnovers"]


class FakeESPN:
    def get(self, path, **params):
        if path == "/scoreboard":
            return {"events": EVENTS}
        if path == "/summary":
            return {"boxscore": {"players": [
                {"team": {"id": "9"}, "statistics": [{"keys": KEYS, "athletes": [
                    {"athlete": {"id": "100", "displayName": "Breanna Stewart", "position": {"abbreviation": "F"}},
                     "starter": True, "stats": ["34", "24", "9-18", "2-5", "9", "3", "1", "1", "2"]},
                    {"athlete": {"id": "101", "displayName": "Bench Player", "position": {"abbreviation": "G"}},
                     "didNotPlay": True, "stats": []}]}]},
                {"team": {"id": "20"}, "statistics": [{"keys": KEYS, "athletes": [
                    {"athlete": {"id": "200", "displayName": "Allisha Gray", "position": {"abbreviation": "G"}},
                     "starter": True, "stats": ["33", "18", "7-15", "3-7", "5", "4", "2", "0", "1"]}]}]}]}}
        if path == "/teams":
            return {"sports": [{"leagues": [{"teams": [{"team": NY}, {"team": ATL}]}]}]}
        if path.endswith("/roster"):
            if "/9/" in path:
                return {"athletes": [{"id": "100", "displayName": "Breanna Stewart", "position": {"abbreviation": "F"}}]}
            return {"athletes": [{"id": "200", "displayName": "Allisha Gray", "position": {"abbreviation": "G"}}]}
        raise AssertionError(path)


wnba_seeder.seed(db, FakeESPN(), 2026, log=lambda *_: None)
wnba_seeder.refresh_rosters(db, FakeESPN(), log=lambda *_: None)

check("registry: WNBA live, right after the NBA; CFB right after the NFL",
      [lg.id for lg in leagues.live()][:6], ["nfl", "cfb", "nba", "wnba", "mlb", "nhl"])
check("undecided playoff slot not stored", db.query(LeagueGame).filter_by(league="wnba", ext_id="f1").count(), 0)
check("season types kept", {g.ext_id: g.season_type for g in db.query(LeagueGame).filter(
    LeagueGame.league == "wnba", LeagueGame.ext_id.in_(["pre1", "r0", "p1"]))},
      {"pre1": "preseason", "r0": "regular", "p1": "postseason"})
check("DNP not stored, made-attempted split, threes",
      (db.query(LeaguePlayer).filter_by(league="wnba", ext_id="101").count(),
       next(s.stats for s in db.query(main.LeaguePlayerGameStat).filter_by(league="wnba"))["threes"]), (0, 2.0))

# The semifinal ends early: its "if necessary" game drops off ESPN's schedule.
EVENTS.append(ev("s5", NOW + timedelta(days=2), NY, ATL, 3))
wnba_seeder.seed(db, FakeESPN(), 2026, log=lambda *_: None)
EVENTS.pop()
wnba_seeder.seed(db, FakeESPN(), 2026, log=lambda *_: None)
check("a playoff game ESPN stopped listing is marked removed (old series doesn't linger)",
      (db.query(LeagueGame).filter_by(league="wnba", ext_id="s5").one().extra or {}).get("status"), "Removed")

main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)
sched = client.get("/schedule?league=wnba&days=10").json()
check("schedule: the next playoff game only (cancelled 'if necessary' game and TBD slot hidden)",
      [(g["away_team_abbr"], g["home_team_abbr"]) for g in sched], [("NY", "ATL")])
check("playoffs: the series score, not the season record", (sched[0]["home_record"], sched[0]["away_record"]),
      ("(2-0)", "(0-2)"))
teams = {t["abbr"]: t["record"] for t in client.get("/hub/teams?league=wnba").json()}
check("team record is the regular season's (no preseason, no playoffs)", teams, {"NY": "12-12", "ATL": "12-12"})
up = db.query(LeagueGame).filter_by(league="wnba", ext_id="p3").one()
ro = client.get(f"/matchups/{up.id}/roster?league=wnba").json()
stewart = next(p for p in ro["away_players"] if p["name"] == "Breanna Stewart")
check("roster with props, position only", (stewart["position"], "POINTS" in stewart["props"]), ("F", True))
pr = client.post(f"/leagues/wnba/players/{stewart['id']}/price?game_id={up.id}&market=POINTS&line=20.5&direction=OVER").json()
check("points projected from her games", (round(pr["projected_stat"]) in range(20, 29), pr["likelihood"] is not None), (True, True))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
