"""
NHL, MLB and soccer end to end, offline: fake clients serving the response
shapes captured from the live APIs (7 Oct 2026), through the seeders, the
roster/props/pricing routes and settlement.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_sports.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi import Depends  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core import clock  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database import mlb_seeder, nhl_seeder, soccer_seeder  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add(User(id=1, email="t@x", age_confirmed_at=datetime(2026, 1, 1)))
db.commit()
T = clock.sports_today()


# --- NHL ------------------------------------------------------------------------------
def nhl_team(tid, abbr, score=None):
    t = {"id": tid, "abbrev": abbr, "placeName": {"default": abbr + "ville"}, "commonName": {"default": "Pucks"}}
    if score is not None:
        t["score"] = score
    return t


class FakeNHL:
    def __init__(self):
        self.games = []
        for i in range(24):
            d = T - timedelta(days=26 - i)
            self.games.append({"id": 2026020000 + i, "season": 20262027, "gameType": 2,
                               "startTimeUTC": f"{d.isoformat()}T23:00:00Z", "gameState": "OFF", "neutralSite": False,
                               "homeTeam": nhl_team(6, "BOS", 4 if i % 2 else 2), "awayTeam": nhl_team(10, "TOR", 2 if i % 2 else 3)})
        d = T + timedelta(days=2)
        self.games.append({"id": 2026020099, "season": 20262027, "gameType": 2, "startTimeUTC": f"{d.isoformat()}T23:00:00Z",
                           "gameState": "FUT", "neutralSite": False, "homeTeam": nhl_team(6, "BOS"),
                           "awayTeam": nhl_team(10, "TOR")})

    def get(self, path):
        if path.startswith("/v1/schedule/"):
            day = date.fromisoformat(path.rsplit("/", 1)[1])
            wk = [g for g in self.games if day <= date.fromisoformat(g["startTimeUTC"][:10]) < day + timedelta(days=7)]
            return {"gameWeek": [{"date": day.isoformat(), "games": wk}]}
        if path.endswith("/boxscore"):
            gid = int(path.split("/")[3])
            g = next(x for x in self.games if x["id"] == gid)
            def side(n):
                return {"forwards": [{"playerId": 100 + n, "name": {"default": "D. Pastrnak" if n == 0 else "A. Matthews"},
                                      "position": "R" if n == 0 else "C", "goals": 1, "assists": 1, "points": 2,
                                      "sog": 4 + (gid % 3), "hits": 1, "blockedShots": 0, "powerPlayGoals": 0, "toi": "19:30"}],
                        "defense": ([{"playerId": 300, "name": {"default": "Gone Guy"}, "position": "D", "goals": 0,
                                      "assists": 0, "points": 0, "sog": 1, "hits": 0, "blockedShots": 1,
                                      "powerPlayGoals": 0, "toi": "18:00"}] if n == 0 and gid % 2 == 0 else []),
                        "goalies": [{"playerId": 200 + n, "name": {"default": "J. Swayman"}, "position": "G",
                                                    "saves": 28, "shotsAgainst": 30, "goalsAgainst": 2, "starter": True, "toi": "60:00"}]}
            return {"gameOutcome": {"lastPeriodType": "OT" if gid % 5 == 0 else "REG"},
                    "homeTeam": {"score": g["homeTeam"]["score"]}, "awayTeam": {"score": g["awayTeam"]["score"]},
                    "playerByGameStats": {"homeTeam": side(0), "awayTeam": side(1)}}
        if path.startswith("/v1/roster/"):
            def pl(i, first, last, pos):
                return {"id": i, "firstName": {"default": first}, "lastName": {"default": last}, "positionCode": pos}
            if "BOS" in path:
                # Goalie 300 played for Boston last month but is on no roster now.
                return {"forwards": [dict(pl(100, "David", "Pastrnak", "R"), headshot="h.png")], "defensemen": [],
                        "goalies": [pl(200, "Jeremy", "Swayman", "G")]}
            return {"forwards": [pl(101, "Auston", "Matthews", "C")], "goalies": [pl(201, "Joseph", "Woll", "G")]}
        raise AssertionError(path)


nhl_seeder.seed(db, FakeNHL(), T - timedelta(days=30), T + timedelta(days=7), log=lambda *_: None)
nhl_seeder.refresh_rosters(db, FakeNHL(), nhl_seeder.Cache(db, "nhl"), log=lambda *_: None)
check("NHL games stored, upcoming unscored", (db.query(LeagueGame).filter_by(league="nhl").count(),
      db.query(LeagueGame).filter_by(league="nhl", home_score=None).count()), (25, 1))
check("roster gives the full name", db.query(LeaguePlayer).filter_by(league="nhl", ext_id="100").one().name, "David Pastrnak")
ot = db.query(LeagueGame).filter_by(league="nhl", ext_id="2026020000").one()
check("OT game: regulation tie recorded", (ot.decided_in, ot.home_score_reg == ot.away_score_reg), ("OT", True))


def _current(session=Depends(main.get_db)):
    return session.query(User).get(1)


main.app.dependency_overrides[main.get_current_user] = _current
client = TestClient(main.app)
up = db.query(LeagueGame).filter_by(league="nhl", ext_id="2026020099").one()
ro = client.get(f"/matchups/{up.id}/roster?league=nhl").json()
home = {p["name"]: p for p in ro["home_players"]}
check("NHL roster: skater and goalie with their own markets",
      ("SHOTS_ON_GOAL" in home["David Pastrnak"]["props"], home["Jeremy Swayman"]["props"][:1]), (True, ["SAVES"]))
check("a player on no current roster isn't listed on last month's team", "Gone Guy" in home, False)
pid = home["David Pastrnak"]["id"]
pr = client.post(f"/leagues/nhl/players/{pid}/price?game_id={up.id}&market=SHOTS_ON_GOAL&line=4.5&direction=OVER").json()
check("shots on goal priced, with a ladder and last-N strip",
      (pr["ladder"]["step"], len(pr["recent_games"]) > 0, 0 < pr["likelihood"]["percentage"] < 100), (1.0, True, True))
ml = client.post(f"/leagues/nhl/games/{up.id}/price?team_id={up.home_team_id}&market=MONEYLINE").json()
check("NHL moneyline priced from the goal model", 1 < ml["likelihood"]["percentage"] < 99, True)
check("NHL schedule served on /schedule too", [g["game_id"] for g in client.get("/schedule?league=nhl").json()], [up.id])

tp = client.get(f"/top-picks?league=nhl&game_id={up.id}")
check("NHL top picks served", (tp.status_code, isinstance(tp.json(), list)), (200, True))
# Dec 2026: soccer has player props now (ESPN match stats).
check("soccer top picks served", client.get("/top-picks?league=epl").status_code, 200)
check("a league without player markets still refuses",
      client.get("/top-picks?league=worldcup").status_code, 400)

# --- past weeks: NHL snapshots ---
from history import archive, report  # noqa: E402
from history.models import ProjectionSnapshot  # noqa: E402
snap = archive.snapshot_upcoming(db, days=10, league="nhl", log=lambda *_: None)
nhl_rows = db.query(ProjectionSnapshot).filter_by(league="nhl", game_id=up.id).all()
check("NHL projections archived for the starters, with week numbers",
      (snap["written"] > 0, {r.market for r in nhl_rows if r.position == "R"} >= {"SHOTS_ON_GOAL", "POINTS"},
       all(r.week for r in nhl_rows)), (True, True, True))

# bet + settle a player prop
b = client.post("/bets", json={"sport": "FOOTBALL", "league": "nhl", "prop_type": "SHOTS_ON_GOAL", "line": 3.5,
                               "direction": "OVER", "is_home": True, "opponent_team_id": up.away_team_id,
                               "subject_kind": "player", "subject_ref": str(pid), "game_ref": str(up.id)}).json()
check("NHL player bet accepted and named", (b.get("player_name"), b.get("league")), ("David Pastrnak", "nhl"))
up.home_score, up.away_score, up.completed = 3, 2, True
db.add(LeaguePlayerGameStat(league="nhl", game_id=up.id, player_id=pid, team_id=up.home_team_id, usage=20,
                            stats={"sog": 5, "goals": 0, "assists": 1, "points": 1}))
db.commit()
res = {x["id"]: x for x in client.post("/bets/resolve").json()["bets"]}
check("settled from the player's line", (res.get(b["id"], {}).get("status"), res.get(b["id"], {}).get("actual_value")), ("WON", 5.0))

archive.fill_actuals(db, log=lambda *_: None, league="nhl")
sog = next(r for r in db.query(ProjectionSnapshot).filter_by(league="nhl", game_id=up.id, market="SHOTS_ON_GOAL")
           if r.player_id == str(pid))
check("NHL actuals filled from the box score; others DNP", (sog.actual, sog.dnp), (5.0, False))
wk = report.weeks(db, "nhl")
check("NHL past weeks listed with a date label", (len(wk) >= 1, "-" in wk[0]["label"] or wk[0]["label"][:3].isalpha()), (True, True))

# --- MLB ------------------------------------------------------------------------------
class FakeMLB:
    def get(self, path, **params):
        if path == "/api/v1/schedule":
            dates = []
            for i in range(8):
                d = T - timedelta(days=9 - i)
                dates.append({"games": [{"gamePk": 900 + i, "gameType": "R", "season": str(T.year),
                                          "gameDate": f"{d.isoformat()}T23:05:00Z", "officialDate": d.isoformat(),
                                          "status": {"abstractGameState": "Final"},
                                          "teams": {"home": {"score": 5, "team": {"id": 144, "name": "Atlanta Braves", "abbreviation": "ATL"}},
                                                    "away": {"score": 3, "team": {"id": 143, "name": "Philadelphia Phillies", "abbreviation": "PHI"}}}}]})
            d = T + timedelta(days=1)
            dates.append({"games": [{"gamePk": 999, "gameType": "D", "season": str(T.year), "gameDate": f"{d.isoformat()}T23:05:00Z",
                                      "officialDate": d.isoformat(), "status": {"abstractGameState": "Preview"},
                                      "teams": {"home": {"team": {"id": 144, "name": "Atlanta Braves", "abbreviation": "ATL"},
                                                         "probablePitcher": {"id": 555}},
                                                "away": {"team": {"id": 143, "name": "Philadelphia Phillies", "abbreviation": "PHI"}}}}]})
            return {"dates": dates}
        if path.endswith("/roster"):
            self.roster_kind = params.get("rosterType")
            if "/144/" in path:
                return {"roster": [{"person": {"id": 555, "fullName": "Chris Sale"}, "position": {"abbreviation": "P"}},
                                   {"person": {"id": 1, "fullName": "Michael Harris II"}, "position": {"abbreviation": "CF"}}]}
            return {"roster": [{"person": {"id": 777, "fullName": "Phillies Guy"}, "position": {"abbreviation": "1B"}}]}
        if path.endswith("/boxscore"):
            return {"teams": {"home": {"players": {
                "ID1": {"person": {"id": 1, "fullName": "Michael Harris II"}, "position": {"abbreviation": "CF"},
                        "stats": {"batting": {"plateAppearances": 4, "hits": 1, "totalBases": 4, "homeRuns": 1, "rbi": 3, "runs": 1}}},
                "ID555": {"person": {"id": 555, "fullName": "Chris Sale"}, "position": {"abbreviation": "P"},
                          "stats": {"pitching": {"battersFaced": 24, "strikeOuts": 8, "outs": 18, "earnedRuns": 2, "gamesStarted": 1}}}}},
                "away": {"players": {}}}}
        raise AssertionError(path)


mlb_seeder.seed(db, FakeMLB(), T - timedelta(days=10), T + timedelta(days=3), log=lambda *_: None)
fm = FakeMLB()
mlb_seeder.refresh_rosters(db, fm, T, log=lambda *_: None)
check("MLB rosters refreshed from the club rosters (active in season)",
      (fm.roster_kind, db.query(LeaguePlayer).filter_by(league="mlb", ext_id="777").one().name),
      # Same window as refresh_rosters (postseason runs into early November).
      ("active" if date(T.year, 3, 15) <= T <= date(T.year, 11, 10) else "40Man", "Phillies Guy"))
nxt = db.query(LeagueGame).filter_by(league="mlb", ext_id="999").one()
check("MLB postseason game stored with probable pitcher", (nxt.season_type, nxt.extra["probable_home"]), ("postseason", 555))
ro = client.get(f"/matchups/{nxt.id}/roster?league=mlb").json()
pit = next(p for p in ro["home_players"] if p["name"] == "Chris Sale")
check("probable starter is the primary pitcher", (pit["position_group"], pit["is_primary"], pit["depth_rank"]), ("pitcher", True, 1))
k = client.post(f"/leagues/mlb/players/{pit['id']}/price?game_id={nxt.id}&market=PITCHER_STRIKEOUTS").json()
check("pitcher strikeouts projected from his starts", round(k["projected_stat"]), 8)
check("postseason game shows the series, not the season record",
      (ro["matchup"]["home_record"], ro["matchup"]["away_record"]), ("(0-0)", "(0-0)"))
nxt.home_score, nxt.away_score = 4, 2
db.commit()
ro2 = client.get(f"/matchups/{nxt.id}/roster?league=mlb").json()
check("series updates with a result", (ro2["matchup"]["home_record"], ro2["matchup"]["away_record"]), ("(1-0)", "(0-1)"))
nxt.home_score = nxt.away_score = None
db.commit()


# --- soccer ------------------------------------------------------------------------------
class FakeFD:
    def get(self, path, **params):
        if "/PL/" not in path and "/CL/" not in path:
            return None
        ms = []
        for i in range(30):
            d = T - timedelta(days=60 - 2 * i)
            ms.append({"id": (5000 if "/PL/" in path else 7000) + i, "utcDate": f"{d.isoformat()}T15:00:00Z", "status": "FINISHED",
                       "stage": "REGULAR_SEASON" if "/PL/" in path else "LEAGUE_STAGE", "matchday": i + 1,
                       "homeTeam": {"id": 57 if i % 2 else 64, "shortName": "Arsenal" if i % 2 else "Liverpool", "tla": "ARS" if i % 2 else "LIV"},
                       "awayTeam": {"id": 64 if i % 2 else 57, "shortName": "Liverpool" if i % 2 else "Arsenal", "tla": "LIV" if i % 2 else "ARS"},
                       "score": {"duration": "REGULAR", "fullTime": {"home": 2, "away": 1 if i % 3 else 2}}})
        d = T + timedelta(days=3)
        ms.append({"id": 5999 if "/PL/" in path else 7999, "utcDate": f"{d.isoformat()}T15:00:00Z", "status": "TIMED",
                   "stage": "REGULAR_SEASON", "homeTeam": {"id": 57, "shortName": "Arsenal", "tla": "ARS"},
                   "awayTeam": {"id": 64, "shortName": "Liverpool", "tla": "LIV"}, "score": {}})
        return {"matches": ms}


for lg in ("epl", "ucl", "laliga"):
    soccer_seeder.seed_competition(db, FakeFD(), lg, 2026, log=lambda *_: None)


class FakeTeams:
    def get(self, path, **params):
        return {"teams": [{"id": 57, "shortName": "Arsenal", "tla": "ARS", "clubColors": "Red / White"},
                          {"id": 64, "shortName": "Liverpool", "tla": "LIV", "clubColors": "Red / White"},
                          {"id": 999, "shortName": "Leeds", "tla": "LEE", "clubColors": "White / Yellow / Blue"}]}


from gamelines import soccer_source  # noqa: E402
check("club colours: white first colour skipped for contrast", soccer_source.club_colors(1, "White / Navy Blue"),
      ("#132257", "#FFFFFF"))
soccer_seeder.seed_colors(db, FakeTeams(), "epl", 2026, log=lambda *_: None)
from gamelines.models import LeagueTeam  # noqa: E402
check("Real Madrid white with blue, Barcelona red with blue",
      (soccer_source.club_colors(86, "White / Purple"), soccer_source.club_colors(81, "Red / Navy Blue / Yellow")),
      (("#FFFFFF", "#00529F"), ("#A50044", "#004D98")))
check("club colours stored (brand override for Arsenal)",
      (db.query(LeagueTeam).filter_by(league="epl", ext_id="57").one().color,
       db.query(LeagueTeam).filter_by(league="epl", ext_id="999").one().color), ("#EF0107", "#1C4FA0"))
g = db.query(LeagueGame).filter_by(league="epl", ext_id="5999").one()
draw = client.post(f"/leagues/epl/games/{g.id}/price?team_id={g.home_team_id}&market=DRAW").json()
win = client.post(f"/leagues/epl/games/{g.id}/price?team_id={g.home_team_id}&market=MONEYLINE").json()
lose = client.post(f"/leagues/epl/games/{g.id}/price?team_id={g.away_team_id}&market=MONEYLINE").json()
check("1X2 sums to ~100 (home win + draw + away win)",
      97 <= win["likelihood"]["percentage"] + draw["likelihood"]["percentage"] + lose["likelihood"]["percentage"] <= 103, True)
check("soccer markets offered", client.get(f"/leagues/epl/games/{g.id}").json()["markets"],
      ["MONEYLINE", "DRAW", "SPREAD", "COMBINED_SCORE", "TEAM_POINTS", "BTTS"])
# draw bet settles; moneyline loses on a draw
mk = lambda prop: client.post("/bets", json={"sport": "FOOTBALL", "league": "epl", "prop_type": prop, "line": 0.5,  # noqa: E731
                                              "direction": "OVER", "is_home": True, "opponent_team_id": g.away_team_id,
                                              "subject_kind": "team", "subject_ref": str(g.home_team_id),
                                              "game_ref": str(g.id)}).json()
bd, bm = mk("DRAW"), mk("MONEYLINE")
g.home_score = g.away_score = 1
g.completed = True
db.commit()
res = {x["id"]: x["status"] for x in client.post("/bets/resolve").json()["bets"]}
check("1-1: draw bet wins, moneyline loses", (res.get(bd["id"]), res.get(bm["id"])), ("WON", "LOST"))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
