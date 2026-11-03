"""
Home, Players/Teams and discovery boards (items 19-20, backend/hub/).
"""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_hub.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core import clock  # noqa: E402
from core.models import Bet, BetDirection, BetStatus, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from hub import discovery  # noqa: E402
from odds.models import PropLine  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = clock.sports_today()
KICK = TODAY + timedelta(days=3)
db.add_all([
    NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"), NFLTeam(id=2, team_abbr="DEN", team_name="Broncos"),
    NFLPlayer(id="wr1", display_name="Steady Receiver", position="WR", team_abbr="KC", roster_season=2026, roster_status="ACT"),
    NFLPlayer(id="qb1", display_name="Starting QB", position="QB", team_abbr="DEN", roster_season=2026, roster_status="ACT"),
])
for i in range(10):
    gid = 500 + i
    db.add(NFLGame(id=gid, game_id_str=f"h{i}", season=2026, week=i + 1, game_date=TODAY - timedelta(days=(10 - i) * 7),
                   home_team_abbr="KC", away_team_abbr="DEN", home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="wr1", game_id=gid, team_abbr="KC", receptions=5, receiving_yards=60.0,
                              targets=7, offense_snaps=55))
    db.add(NFLPlayerGameStats(player_id="qb1", game_id=gid, team_abbr="DEN", pass_attempts=32, pass_completions=21,
                              passing_yards=230.0 + 40 * (i % 2), passing_tds=2, offense_snaps=65))
db.add(NFLGame(id=900, game_id_str="up", season=2026, week=11, game_date=KICK, kickoff_time="13:00",
               home_team_abbr="KC", away_team_abbr="DEN"))
NOW = datetime.now(timezone.utc)
db.add(PropLine(league="nfl", game_ref="900", subject_ref="wr1", market="RECEIVING_YARDS", book="prizepicks",
                line=45.5, fetched_at=NOW))
db.add(PropLine(league="nfl", game_ref="900", subject_ref="qb1", market="PASSING_YARDS", book="prizepicks",
                line=249.5, fetched_at=NOW))
users = [User(id=i, email=f"u{i}@x", username=f"user{i}", visibility="public") for i in range(1, 5)]
users.append(User(id=9, email="p@x", username="private1", visibility="private"))
db.add_all(users)
db.commit()


def bet(uid, **kw):
    b = Bet(user_id=uid, sport=Sport.FOOTBALL, prop_type="RECEIVING_YARDS", line=45.5, direction=BetDirection.OVER,
            nfl_player_id="wr1", nfl_game_id=900, opponent_team_id=2, is_home=True, status=BetStatus.PENDING,
            created_at=NOW - timedelta(hours=1))
    for k, v in kw.items():
        setattr(b, k, v)
    db.add(b)
    return b


for uid in (1, 2, 3, 9):
    bet(uid)
# user 1: ten auto-settled wins at 60% each; user 2: ten wins, all manual overrides.
for uid, how in ((1, "auto"), (2, "manual")):
    for i in range(10):
        # No game attached: decided on the settle date (yesterday), inside the window.
        bet(uid, nfl_game_id=None, status=BetStatus.WON, settled_by=how, model_p_hit=60.0,
            settled_at=NOW - timedelta(days=1), created_at=NOW - timedelta(days=2))
db.commit()

main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)

# --- home: upcoming ---------------------------------------------------------------------------
up = client.get("/hub/upcoming").json()
check("upcoming games across sports, NFL game listed",
      [(g["league"], g["game_id"]) for g in up["games"] if g["league"] == "nfl"], [("nfl", 900)])
again = client.get("/hub/upcoming").json()
check("served from the cache the second time", again["computed_at"], up["computed_at"])

tp = client.get("/hub/top-picks").json()
probs = [p["probability"] for p in tp["picks"]]
check("home top picks: every sport merged, highest probability first", (isinstance(tp["leagues"], list), probs == sorted(probs, reverse=True)),
      (True, True))

# --- players / teams ----------------------------------------------------------------------------
found = client.get("/hub/players?q=steady").json()
check("global search finds him across sports", [(p["league"], p["id"], p["team_abbr"]) for p in found], [("nfl", "wr1", "KC")])
check("search needs a league or two letters", client.get("/hub/players?q=s").status_code, 400)
check("filter by position", [p["id"] for p in client.get("/hub/players?league=nfl&position=QB").json()], ["qb1"])
pd = client.get("/hub/players/nfl/wr1").json()
check("player page: next game, opponent, role, markets",
      (pd["matchup"]["game_id"], pd["opponent"]["abbr"], pd["role"], "RECEIVING_YARDS" in pd["props"], pd["is_home"]),
      (900, "DEN", "Starter", True, True))
check("unknown player 404s", client.get("/hub/players/nfl/nobody").status_code, 404)
teams = client.get("/hub/teams?league=nfl").json()
check("teams with records", {t["abbr"]: t["record"] for t in teams}, {"KC": "10-0", "DEN": "0-10"})
td = client.get("/hub/teams/nfl/1").json()
check("team page: schedule, next game, roster",
      (len(td["games"]), td["next_game"]["game_id"], [p["name"] for p in td["roster"]]),
      (11, 900, ["Steady Receiver"]))

# --- line history: posted lines first, our projected line where none was fetched -------------------
from history.models import ProjectionSnapshot  # noqa: E402
db.add(PropLine(league="nfl", game_ref="509", subject_ref="wr1", market="RECEIVING_YARDS", book="prizepicks",
                line=55.5, fetched_at=NOW - timedelta(days=8)))
db.add(ProjectionSnapshot(league="nfl", game_id=508, player_id="wr1", market="RECEIVING_YARDS", projected=63.0,
                          line=65.5, line_source="recent", generated_at=datetime.utcnow() - timedelta(days=15), kind="live"))
db.commit()
lh = client.get("/hub/players/nfl/wr1/lines?market=RECEIVING_YARDS").json()
by = {g["game_id"]: g for g in lh["games"]}
check("posted line graded against the actual", [(b["book_name"], b["line"], b["result"]) for b in by[509]["books"]],
      [("PrizePicks", 55.5, "OVER")])
check("no posted line: our projected line, labelled", (by[508]["books"], by[508]["projected_line"]["line"],
                                                      by[508]["projected_line"]["result"]), ([], 65.5, "UNDER"))
check("the upcoming game isn't in the history", 900 in by, False)
check("summary per book", sorted((t["book_name"], t["over"], t["under"]) for t in lh["summary"]),
      [("PrizePicks", 1, 0), ("Projected line", 0, 1)])

# --- trends -----------------------------------------------------------------------------------------
tr = client.get("/hub/trends?league=nfl").json()
wr = next(t for t in tr["items"] if t["player_id"] == "wr1")
check("10 of 10 over today's line, streak 10, clean context",
      (wr["overs"], wr["games"], wr["streak"], wr["context"]["clean"]),
      (10, 10, {"side": "OVER", "length": 10}, True))
check("projection and probability beside the trend", (wr["projection"] is not None, wr["p_side"] is not None,
                                                      wr["agrees"]), (True, True, True))
check("the definition is stated", "today's posted line" in tr["definition"], True)
check("windows carried for Last 5 / Last 10 (26a)",
      (wr["windows"]["last10"]["hot"], wr["windows"]["last5"]["games"], wr["windows"]["last5"]["hot"]), (True, 5, True))
w = discovery.windows([30, 30, 30, 30, 30, 10, 10, 10, 10, 10], 20)
check("hot over the last 5 only: qualifies though 5/10 overall",
      (w["last5"]["hot"], w["last10"]["hot"], w["last10"]["cold"], discovery.qualifies([30] * 5 + [10] * 5, 20)),
      (True, False, False, True))
check("too few games: no window qualifies", discovery.qualifies([30, 30, 30], 20), False)
check("a player near his line isn't a trend", any(t["player_id"] == "qb1" for t in tr["items"]), False)
check("no lines, no trends (other leagues)", client.get("/hub/trends?league=nba").json()["items"], [])

# --- popular picks ---------------------------------------------------------------------------------
pop = discovery.popular(db, "week")
item = next(i for i in pop["items"] if i["subject_ref"] == "wr1")
check("counted once per public user (private excluded)", item["users"], 3)
check("model's number beside it", item["model_p_hit"] is not None, True)
for b in db.query(Bet).filter(Bet.user_id == 3, Bet.nfl_game_id == 900):
    b.user_id = 9                                                   # now only two public users
db.commit()
check("below the minimum distinct users it's hidden", discovery.popular(db, "week")["items"], [])

# --- public users -------------------------------------------------------------------------------------
board = client.get("/hub/users?window=month").json()
names = [u["username"] for u in board["users"]]
check("auto-verified results only: the manual-override user doesn't qualify", names, ["user1"])
u1 = board["users"][0]
check("win rate beside average probability and vs-expected",
      (u1["win_rate"], u1["avg_probability"], u1["vs_expected"]), (100, 60, 4.0))
check("recent plays listed with the model's probability",
      (len(u1["plays"]), any(l["model_p_hit"] == 60.0 for p in u1["plays"] for l in p["legs"])), (5, True))
check("disclaimer present", "don't predict" in board["disclaimer"], True)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
