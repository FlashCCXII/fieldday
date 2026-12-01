"""Soccer player props (Dec 2026): ESPN match stats -> league tables -> props (gamelines/espn_soccer.py)."""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_soccer_players.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from gamelines import espn_soccer as es  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# Trimmed from the live responses (30 Nov 2026, eng.1 event 401879229).
STATS = {"splits": {"categories": [
    {"name": "general", "stats": [{"name": "minutes", "value": 90.0}, {"name": "starts", "value": 1.0},
                                  {"name": "foulsCommitted", "value": 1.0}, {"name": "avgRatingFromUser", "value": 0.0}]},
    {"name": "offensive", "stats": [{"name": "totalShots", "value": 3.0}, {"name": "shotsOnTarget", "value": 0.0},
                                    {"name": "totalGoals", "value": 0.0}, {"name": "goalAssists", "value": 0.0},
                                    {"name": "totalPasses", "value": 22.0}, {"name": "expectedGoals", "value": 0.642}]},
    {"name": "goalKeeping", "stats": [{"name": "saves", "value": 0.0}]}]}}
st = es.parse_stats(STATS)
check("keeps the market stats, drops the rest", (st["totalShots"], st["totalPasses"], st["expectedGoals"],
                                                 "avgRatingFromUser" in st), (3.0, 22.0, 0.642, False))
check("athlete: name and position", es.parse_athlete({"displayName": "Alexander Isak",
                                                      "position": {"name": "Forward", "abbreviation": "F"}}),
      {"name": "Alexander Isak", "position": "F"})
ros = es.parse_roster({"entries": [
    {"playerId": 235662, "starter": True, "athlete": {"$ref": "http://x/athletes/235662"},
     "statistics": {"$ref": "http://x/roster/235662/statistics/0"}, "subbedIn": {"didSub": False}}]})
check("roster entries", (ros[0]["id"], ros[0]["starter"], ros[0]["stats_ref"].endswith("/0")), ("235662", True, True))
SB = {"events": [{"id": "401879229", "date": "2026-11-29T12:00Z", "competitions": [{
    "status": {"type": {"completed": True}},
    "competitors": [{"homeAway": "home", "team": {"id": "368", "abbreviation": "EVE", "displayName": "Everton",
                                                   "shortDisplayName": "Everton"}},
                    {"homeAway": "away", "team": {"id": "364", "abbreviation": "LIV", "displayName": "Liverpool",
                                                   "shortDisplayName": "Liverpool"}}]}]},
    {"id": "401879230", "date": "2026-11-29T14:05Z", "competitions": [{
        "status": {"type": {"completed": True}},
        "competitors": [{"homeAway": "home", "team": {"id": "382", "abbreviation": "MNC", "displayName": "Manchester City",
                                                       "shortDisplayName": "Man City"}},
                        {"homeAway": "away", "team": {"id": "359", "abbreviation": "ARS", "displayName": "Arsenal",
                                                       "shortDisplayName": "Arsenal"}}]}]}]}
events = es.parse_events(SB)
check("scoreboard events", [(e["id"], e["home"]["abbr"], e["away"]["abbr"]) for e in events],
      [("401879229", "EVE", "LIV"), ("401879230", "MNC", "ARS")])

T = lambda name, abbr: types.SimpleNamespace(name=name, abbr=abbr)  # noqa: E731
G = types.SimpleNamespace(start_time=datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc), game_date=date(2026, 11, 29))
check("matched by abbreviation", es.match_event(G, T("Everton", "EVE"), T("Liverpool", "LIV"), events)["id"], "401879229")
check("matched by name when abbreviations differ (MCI vs MNC)",
      es.match_event(G, T("Man City", "MCI"), T("Arsenal", "ARS"), events)["id"], "401879230")
check("both sides must match", es.match_event(G, T("Man City", "MCI"), T("Liverpool", "LIV"), events), None)
far = types.SimpleNamespace(start_time=datetime(2026, 12, 6, 14, 0, tzinfo=timezone.utc), game_date=date(2026, 12, 6))
check("kickoff more than 12 hours apart: no match", es.match_event(far, T("Everton", "EVE"), T("Liverpool", "LIV"), events),
      None)

# --- the seeder, against a fake ESPN -----------------------------------------------------------
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database import soccer_seeder  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([LeagueTeam(id=1, league="epl", ext_id="62", name="Everton", abbr="EVE"),
            LeagueTeam(id=2, league="epl", ext_id="64", name="Liverpool", abbr="LIV")])
d0 = date.today() - timedelta(days=60)
for i in range(7):
    k = datetime.combine(d0 + timedelta(days=7 * i), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=15)
    db.add(LeagueGame(id=i + 1, league="epl", ext_id=str(9000 + i), season=2026, game_date=k.date(), start_time=k,
                      home_team_id=1, away_team_id=2, home_score=1, away_score=1, completed=True))
db.add(LeagueGame(id=99, league="epl", ext_id="9999", season=2026, game_date=date.today() + timedelta(days=3),
                  start_time=datetime.now(timezone.utc) + timedelta(days=3), home_team_id=1, away_team_id=2, completed=False))
db.commit()


class FakeESPN:
    def __init__(self):
        self.calls = 0

    def scoreboard(self, league, day):
        self.calls += 1
        k = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=15)
        return {"events": [{"id": f"e{day.isoformat()}", "date": k.isoformat().replace("+00:00", "Z"), "competitions": [{
            "status": {"type": {"completed": True}},
            "competitors": [{"homeAway": "home", "team": {"id": "368", "abbreviation": "EVE", "displayName": "Everton"}},
                            {"homeAway": "away", "team": {"id": "364", "abbreviation": "LIV", "displayName": "Liverpool"}}]}]}]}

    def roster(self, league, event_id, team_id):
        self.calls += 1
        pid = {"368": "100", "364": "200"}[team_id]
        return {"entries": [{"playerId": int(pid), "starter": True, "athlete": {"$ref": f"a/{pid}"},
                             "statistics": {"$ref": f"s/{event_id}/{pid}"}},
                            {"playerId": 999, "starter": False, "athlete": {"$ref": "a/999"}, "statistics": {"$ref": "s/x/999"}}]}

    def get(self, url, **_):
        self.calls += 1
        if url.startswith("a/"):
            return {"displayName": {"a/100": "Ever Striker", "a/200": "Liv Keeper"}.get(url, "Bench"),
                    "position": {"name": "Goalkeeper" if url == "a/200" else "Forward"}}
        if url.endswith("/999"):
            return {"splits": {"categories": [{"name": "general", "stats": [{"name": "minutes", "value": 0.0}]}]}}
        n = int(url.split("/")[1][-2:]) % 5
        return {"splits": {"categories": [
            {"name": "general", "stats": [{"name": "minutes", "value": 90.0}]},
            {"name": "offensive", "stats": [{"name": "totalShots", "value": float(n + 1)},
                                            {"name": "shotsOnTarget", "value": 1.0}, {"name": "totalGoals", "value": 0.0},
                                            {"name": "goalAssists", "value": 0.0}, {"name": "totalPasses", "value": 30.0}]},
            {"name": "goalKeeping", "stats": [{"name": "saves", "value": 4.0}]}]}}


espn = FakeESPN()
res = soccer_seeder.seed_player_stats(db, espn, "epl", d0, log=lambda *_: None)
check("every finished match found and stored; unused subs skipped", (res["matches"], res["player_games"], res["unmatched"]),
      (7, 14, 0))
striker = db.query(LeaguePlayer).filter_by(league="epl", ext_id="100").one()
keeper = db.query(LeaguePlayer).filter_by(league="epl", ext_id="200").one()
check("names and positions from ESPN", (striker.name, striker.position, keeper.position), ("Ever Striker", "F", "G"))
check("the ESPN event id is kept on our fixture", db.get(LeagueGame, 1).extra.get("espn_event", "").startswith("e"), True)
check("usage = minutes", db.query(LeaguePlayerGameStat).filter_by(game_id=1, player_id=striker.id).one().usage, 90.0)
again = soccer_seeder.seed_player_stats(db, FakeESPN(), "epl", d0, log=lambda *_: None)
check("resumable: stored matches aren't fetched again", again["matches"], 0)
check("a time budget stops the run cleanly",
      soccer_seeder.seed_player_stats(db, FakeESPN(), "epl", d0, budget_s=-1, log=lambda *_: None)["matches"], 0)

# --- props ------------------------------------------------------------------------------------
from gamelines import props  # noqa: E402
from core import leagues  # noqa: E402

check("forward markets: shots, on target, goals, assists, passes", props.markets_for("epl", "F"),
      ["SHOTS", "SHOTS_ON_TARGET", "GOALS", "ASSISTS", "PASSES"])
check("keeper markets", props.markets_for("epl", "G"), ["SAVES"])
p = props.project(db, "epl", striker.id, "SHOTS", 2)
check("a shots projection from his matches", (p["games"], p["mean"] > 0), (7, True))
r = props.roster(db, "epl", db.get(LeagueGame, 99), 1, True)
check("roster grouped by position", [(x["name"], x["position_group"]) for x in r], [("Ever Striker", "forward")])
check("every soccer competition offers player markets",
      all(leagues.get(lg).has_player_markets for lg in ("epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")), True)
db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
