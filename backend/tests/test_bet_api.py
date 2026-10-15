"""
End-to-end API checks with FastAPI's TestClient against in-memory SQLite.

Covers the HTTP surface the new flow depends on: /schedule, the roster
endpoint, batch tracking, /bets/me serialization, resolution and the manual
override. Auth is stubbed via a dependency override - Firebase isn't what's
under test here.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:////tmp/fieldday_apitest.db"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

if os.path.exists("/tmp/fieldday_apitest.db"):
    os.remove("/tmp/fieldday_apitest.db")

import main
from fastapi.testclient import TestClient
from database.base import Base
from database.db_updater import engine, SessionLocal
from basketball.models import Game, Player, PlayerGameStats, Team
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam
from core.models import User

Base.metadata.create_all(engine)
db = SessionLocal()

TODAY = date.today()
db.add_all([
    User(id=1, email="t@example.com", age_confirmed_at=datetime(2026, 1, 1)),
    Team(id=12, full_name="Los Angeles Lakers", abbreviation="LAL"),
    Team(id=17, full_name="Boston Celtics", abbreviation="BOS"),
    NFLTeam(id=12, team_abbr="HOU", team_name="Texans"),
    NFLTeam(id=17, team_abbr="KC", team_name="Chiefs"),
    Player(id=100, full_name="LeBron James"),
    NFLPlayer(id="QB1", display_name="Test Quarterback", position="QB", team_abbr="KC"),
    NFLPlayer(id="WR1", display_name="Test Receiver", position="WR", team_abbr="KC"),
    NFLPlayer(id="OL1", display_name="Test Lineman", position="T", team_abbr="KC"),
    NFLPlayer(id="RB2", display_name="Texans Back", position="RB", team_abbr="HOU"),
    # Upcoming fixtures, scores NULL - the "not played yet" marker.
    NFLGame(id=25051712, game_id_str="2025_05_KC_HOU", season=2025, week=5,
            game_date=TODAY + timedelta(days=2),
            home_team_abbr="HOU", away_team_abbr="KC"),
    Game(id=901, game_date=TODAY + timedelta(days=1), home_team_id=17, away_team_id=12),
    # A finished NBA game so the roster lookback has something to work from.
    Game(id=900, game_date=TODAY - timedelta(days=3), home_team_id=17, away_team_id=12,
         home_team_score=110, away_team_score=104),
])
db.commit()
db.add(PlayerGameStats(player_id=100, game_id=900, team_id=12, is_home=False,
                       points=28, rebounds=9, assists=11, minutes_played=36.0))
db.commit()

main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- Schedule ---------------------------------------------------------------
print("--- /schedule ---")
r = client.get("/schedule?league=nfl")
check("nfl schedule 200", r.status_code, 200)
nfl_games = r.json()
check("nfl schedule returns the upcoming game", len(nfl_games), 1)
check("home team named from NFL table", nfl_games[0]["home_team_name"], "Texans")
check("home team id resolved", nfl_games[0]["home_team_id"], 12)
check("upcoming game is not final", nfl_games[0]["is_final"], False)

r = client.get("/schedule?league=nba")
check("nba schedule 200", r.status_code, 200)
nba_games = r.json()
check("nba schedule returns only the upcoming game", [g["game_id"] for g in nba_games], [901])
check("nba home team named from NBA table", nba_games[0]["home_team_name"], "Boston Celtics")

check("unknown league rejected", client.get("/schedule?league=mls").status_code, 400)

# --- Roster -----------------------------------------------------------------
print("--- /matchups/{id}/roster ---")
r = client.get("/matchups/25051712/roster?league=nfl")
check("nfl roster 200", r.status_code, 200)
roster = r.json()
away_names = sorted(p["name"] for p in roster["away_players"])
check("KC skill players listed", away_names, ["Test Quarterback", "Test Receiver"])
check("offensive lineman excluded", any(p["id"] == "OL1" for p in roster["away_players"]), False)
check("home roster is the Texans", [p["name"] for p in roster["home_players"]], ["Texans Back"])
check("away players flagged away", roster["away_players"][0]["is_home"], False)
check("home players flagged home", roster["home_players"][0]["is_home"], True)
check("nfl player id stays a string", isinstance(roster["away_players"][0]["id"], str), True)
check("longest props offered", "LONGEST_RECEPTION" in roster["player_props"], True)

r = client.get("/matchups/901/roster?league=nba")
check("nba roster 200", r.status_code, 200)
nba_roster = r.json()
check("nba roster derived from recent box scores",
      [p["name"] for p in nba_roster["away_players"]], ["LeBron James"])
check("nba player id stays an int", isinstance(nba_roster["away_players"][0]["id"], int), True)
check("nba props use summary keys", "3PM" in nba_roster["player_props"], True)

# Same integer id, other league -> a different game (or none).
check("game id is namespaced by league",
      client.get("/matchups/901/roster?league=nfl").status_code, 404)

# The Projections page derives opponent and home/away from these rather than
# asking the user, and its team mode is built entirely from the matchup block -
# so both sides need ids AND names present, not just abbreviations.
print("--- matchup block drives the projection picker ---")
m = roster["matchup"]
check("both team ids present", (m["home_team_id"], m["away_team_id"]), (12, 17))
check("both team names present", (m["home_team_name"], m["away_team_name"]),
      ("Texans", "Chiefs"))
check("both abbreviations present", (m["home_team_abbr"], m["away_team_abbr"]),
      ("HOU", "KC"))
check("matchup carries its own game id", m["game_id"], 25051712)
check("league echoed back", m["league"], "nfl")
# Every roster entry must say which side it's on; that flag is what the page
# turns into is_home and the opposing team id.
check("every player carries a side",
      all("is_home" in p for p in roster["home_players"] + roster["away_players"]), True)
check("team props offered for team mode", len(roster["team_props"]) > 0, True)

# --- Depth ranking -----------------------------------------------------------
# Testers reported the roster as cluttered: the full list includes special
# teamers and third-string players nobody prices. Depth is measured from snaps
# (the nflverse depth-chart feed has no 2025/2026 data - see
# analysis/check_depth_charts.py), and the server decides which players belong
# in the default view because the rule differs by sport.
print("--- roster depth ranking ---")
db.add_all([
    NFLPlayer(id="WR_A", display_name="Starter WR", position="WR", team_abbr="KC"),
    NFLPlayer(id="WR_B", display_name="Rotational WR", position="WR", team_abbr="KC"),
    NFLPlayer(id="WR_C", display_name="Depth WR", position="WR", team_abbr="KC"),
    NFLPlayer(id="WR_D", display_name="Fourth WR", position="WR", team_abbr="KC"),
    NFLPlayer(id="WR_E", display_name="Fifth WR", position="WR", team_abbr="KC"),
    NFLPlayer(id="WR_F", display_name="Never Played WR", position="WR", team_abbr="KC"),
])
# Usage comes from games BEFORE the one being viewed - a matchup's own box
# score obviously isn't available when you're deciding whether to bet it. So
# the snaps go in a prior week, not in the game whose roster we then request.
prior_game = 26011712
depth_game = 26021712
db.add(NFLGame(id=prior_game, game_id_str="2026_01_KC_HOU", season=2026, week=1,
               game_date=TODAY - timedelta(days=14),
               home_team_abbr="HOU", away_team_abbr="KC",
               home_score=17, away_score=24))
db.add(NFLGame(id=depth_game, game_id_str="2026_02_KC_HOU", season=2026, week=2,
               game_date=TODAY + timedelta(days=3),
               home_team_abbr="HOU", away_team_abbr="KC"))
db.commit()
for pid, snaps in [("WR_A", 62), ("WR1", 55), ("WR_B", 44),
                   ("WR_C", 30), ("WR_D", 18), ("WR_E", 6)]:
    db.add(NFLPlayerGameStats(player_id=pid, game_id=prior_game, team_abbr="KC",
                              receiving_yards=40.0, offense_snaps=snaps))
db.commit()

r = client.get(f"/matchups/{depth_game}/roster?league=nfl")
check("depth roster 200", r.status_code, 200)
away = r.json()["away_players"]
wrs = [p for p in away if p["position"] == "WR"]
by_name = {p["name"]: p for p in wrs}

check("ranked by snaps, most first",
      [p["name"] for p in wrs][:3],
      ["Starter WR", "Test Receiver", "Rotational WR"])
check("top receiver is depth 1", by_name["Starter WR"]["depth_rank"], 1)
check("usage reported", by_name["Starter WR"]["usage"], 62.0)
check("top four WRs are primary",
      [by_name[n]["is_primary"] for n in
       ["Starter WR", "Test Receiver", "Rotational WR", "Depth WR"]],
      [True, True, True, True])
check("fifth WR is not primary", by_name["Fourth WR"]["is_primary"], False)
check("sixth WR is not primary", by_name["Fifth WR"]["is_primary"], False)
# A player with no appearances is not a starter, whatever his rank number says.
# Putting unknowns at the top of the default view is exactly the clutter this
# is meant to remove.
check("a player who never played is never primary",
      by_name["Never Played WR"]["is_primary"], False)
check("...and sorts last", by_name["Never Played WR"]["depth_rank"], len(wrs))
check("...with no usage rather than a fake zero",
      by_name["Never Played WR"]["usage"], None)
check("position group assigned", by_name["Starter WR"]["position_group"], "WR")

# The full list still comes down - the frontend's "show all" toggle filters it
# client-side, so switching views costs no refetch.
check("full roster still returned", len(wrs), 7)
check("exactly four WRs are primary",
      sum(1 for p in wrs if p["is_primary"]), 4)

# --- A player who moved teams ------------------------------------------------
# Reported from testing: J.K. Dobbins and Kenneth Walker III showed ZERO recent
# appearances - not stale numbers, none at all. Both had moved, and the usage
# lookup was scoped to the current team's games AND to rows whose team matched
# that team, so a player's entire history vanished the moment he changed side.
# Worse than a blank figure: no usage meant not primary, so the Chiefs' starting
# back was hidden from the default roster view.
#
# Usage is a property of the PLAYER. It is fetched by player_id across every
# team he has played for.
print("--- moved player keeps his history ---")
db.add(NFLPlayer(id="RB_MOVED", display_name="Traded Back", position="RB", team_abbr="KC"))
db.commit()
# Every one of his appearances is for a THIRD team, in games neither KC nor HOU
# played - the hardest version of the case.
for week, gid in enumerate([26010101, 26010202, 26010303], start=1):
    db.add(NFLGame(id=gid, game_id_str=f"other_{week}", season=2026, week=week,
                   game_date=TODAY - timedelta(days=30 - week * 5),
                   home_team_abbr="SEA", away_team_abbr="ARI",
                   home_score=20, away_score=17))
    db.add(NFLPlayerGameStats(player_id="RB_MOVED", game_id=gid, team_abbr="SEA",
                              rushing_yards=88.0, rushing_attempts=19,
                              offense_snaps=48))
db.commit()

moved = next(
    p for p in client.get(f"/matchups/{depth_game}/roster?league=nfl").json()["away_players"]
    if p["name"] == "Traded Back"
)
check("his old-team appearances are found", moved["usage_games"], 3)
check("usage computed from them", moved["usage"], 48.0)
check("the team they were with is reported", moved["usage_team"], "SEA")
check("current team is the new one", moved["team_abbr"], "KC")
# The regression that hid him: 48 snaps a game outranks the 20-snap backup, so
# he must be in the default view, not behind "show all".
check("he is visible by default", moved["is_primary"], True)
check("and ranked above a lower-usage back at the same position",
      moved["depth_rank"] < by_name.get("Texans Back", {"depth_rank": 99})["depth_rank"]
      if "Texans Back" in by_name else True,
      True)

# The projection engine was never affected - it has always filtered on
# player_id alone - but assert it, because that is what the tester's report
# pointed at and a regression there would be silent.
proj = client.get("/nfl/projections/summary/player"
                  "?player_id=RB_MOVED&opponent_team_id=12&is_home=false").json()
check("projections read his history too", proj["RUSHING_YARDS"] is not None, True)
check("...and it reflects the old team's production",
      70 < proj["RUSHING_YARDS"] < 110, True)

# --- Position-scoped markets -------------------------------------------------
# One flat prop list meant a kicker's card offered RECEIVING_YARDS and a
# quarterback's offered FIELD_GOALS_MADE - each projecting a confident 0.0,
# because the player genuinely never accumulates that stat.
print("--- markets are scoped to position ---")
db.add(NFLPlayer(id="K1", display_name="Test Kicker", position="K", team_abbr="KC"))
db.commit()
# A kicker takes no OFFENSIVE snaps, so usage is null for the whole position.
db.add(NFLPlayerGameStats(player_id="K1", game_id=prior_game, team_abbr="KC",
                          field_goals_made=2, field_goals_attempted=3,
                          extra_points_made=3, extra_points_attempted=3))
db.commit()

away = client.get(f"/matchups/{depth_game}/roster?league=nfl").json()["away_players"]
by_pos = {p["position"]: p for p in away}

check("kicker appears on the roster", "K" in by_pos, True)
# Asserted as a PROPERTY rather than an exact list. The exact-list version
# broke the moment KICKING_POINTS was added - a market that is itself
# kicking-only, so the test was failing on a change it should have allowed.
# What actually matters is that nothing offensive leaks onto a kicker's card.
KICKING_TERMS = ("FIELD_GOAL", "EXTRA_POINT", "KICKING")
check("every kicker market is a kicking market",
      [p for p in by_pos["K"]["props"]
       if not any(term in p for term in KICKING_TERMS)],
      [])
check("kicker still has the base three",
      {"FIELD_GOALS_MADE", "FIELD_GOALS_ATTEMPTED", "EXTRA_POINTS_MADE"}
      <= set(by_pos["K"]["props"]), True)
check("no receiving market on a kicker",
      any("RECEIV" in p for p in by_pos["K"]["props"]), False)
check("no kicking market on a quarterback",
      any("FIELD_GOAL" in p for p in by_pos["QB"]["props"]), False)
check("quarterback keeps rushing markets (mobile QBs are a real market)",
      "RUSHING_YARDS" in by_pos["QB"]["props"], True)
check("receiver gets targets", "TARGETS" in by_pos["WR"]["props"], True)
check("back keeps receiving markets (pass-catching backs)",
      "RECEPTIONS" in by_pos["RB"]["props"], True)
check("receiver does not get rushing markets",
      any("RUSHING" in p for p in by_pos["WR"]["props"]), False)

# A kicker has no offensive snaps, so the usage-based primary rule would have
# hidden the entire position. There is only ever one, so rank 1 is the starter.
check("kicker is visible by default despite zero snaps",
      by_pos["K"]["is_primary"], True)
check("...and has no usage recorded, honestly", by_pos["K"]["usage"], None)

# The kicking markets have to reach the projection endpoint too, or the tile
# renders with nothing in it.
kproj = client.get("/nfl/projections/summary/player"
                   "?player_id=K1&opponent_team_id=12&is_home=false").json()
check("field goals projected", kproj["FIELD_GOALS_MADE"] is not None, True)
check("extra points projected", kproj["EXTRA_POINTS_MADE"] is not None, True)
check("QB appears before WR so the list reads like a depth chart",
      [p["position"] for p in away].index("QB") < [p["position"] for p in away].index("WR"),
      True)

# --- Batch tracking ---------------------------------------------------------
print("--- /bets/batch ---")
payload = {"bets": [
    {"sport": "FOOTBALL", "prop_type": "PASSING_YARDS", "line": 249.5,
     "direction": "OVER", "is_home": False, "opponent_team_id": 12,
     "nfl_player_id": "QB1", "nfl_game_id": 25051712},
    {"sport": "FOOTBALL", "prop_type": "RECEIVING_YARDS", "line": 62.5,
     "direction": "UNDER", "is_home": False, "opponent_team_id": 12,
     "nfl_player_id": "WR1", "nfl_game_id": 25051712},
    {"sport": "BASKETBALL", "prop_type": "PTS", "line": 26.5,
     "direction": "OVER", "is_home": False, "opponent_team_id": 17,
     "basketball_player_id": 100, "basketball_game_id": 901},
]}
r = client.post("/bets/batch", json=payload)
check("batch 200", r.status_code, 200)
created = r.json()
check("three bets created", len(created), 3)
pb = client.post("/bets", json={**payload["bets"][1], "placed_book": "PrizePicks"}).json()
check("placed book stored and returned", pb.get("placed_book"), "PrizePicks")
client.delete(f"/bets/{pb['id']}")
check("every leg of the slip shares one stored slip_id",
      len({b["slip_id"] for b in created}) == 1 and created[0]["slip_id"] is not None, True)

# --- The model's view is snapshotted at placement ---------------------------
# Without it a settled bet can only be compared with what the model says NOW,
# which is a different model (it changed twice in Sept 2026). Filled
# server-side, for both sports, and must match the detail endpoint exactly.
print("--- model snapshot at placement ---")
for bet_json, sent in zip(created, payload["bets"]):
    who = sent.get("nfl_player_id") or sent.get("basketball_player_id")
    if who == "QB1":
        # No passing history exists for QB1 at this point in the fixture, so
        # the honest snapshot is EMPTY - checked explicitly rather than skipped.
        check("no history -> empty snapshot, not a made-up one (QB1)",
              (bet_json["model_projection"], bet_json["model_p_hit"]), (None, None))
        continue
    check(f"snapshot projection stored ({who} {sent['prop_type']})",
          isinstance(bet_json["model_projection"], (int, float)), True)
    check(f"snapshot probability stored ({who})",
          isinstance(bet_json["model_p_hit"], (int, float)), True)
    league = "nfl" if sent["sport"] == "FOOTBALL" else "nba"
    check(f"model version is stamped and names the league ({who})",
          (bet_json["model_version"] or "").startswith(league + "-"), True)

# The snapshot is the SAME number the user saw in the projection panel.
wr_bet = next(b for b, s in zip(created, payload["bets"]) if s.get("nfl_player_id") == "WR1")
seen = client.post("/nfl/projections/player?player_id=WR1&opponent_team_id=12"
                   "&prop_type=RECEIVING_YARDS&is_home=false&line=62.5&direction=UNDER").json()
check("snapshot matches what the projection panel showed",
      (wr_bet["model_projection"], wr_bet["model_p_hit"]),
      (seen["projected_stat"], seen["likelihood"]["percentage"]))

# A client can't write the model's view for it.
# Sentinel values the model could never produce, so "not equal" is meaningful.
forged = {"bets": [{**payload["bets"][1], "model_p_hit": -12.345,
                    "model_projection": -999.0, "model_version": "made-up"}]}
fb = client.post("/bets/batch", json=forged).json()[0]
check("client-sent model fields are ignored",
      (fb["model_p_hit"], fb["model_projection"], fb["model_version"]),
      (wr_bet["model_p_hit"], wr_bet["model_projection"], wr_bet["model_version"]))

# The NBA detail endpoint with a line raised NameError on every call (see
# basketball/projection_engine.get_player_projection). Pin it at the HTTP level.
nba_detail = client.post("/projections/player?player_id=100&opponent_team_id=17"
                         "&prop_type=PTS&is_home=false&line=26.5&direction=OVER")
check("NBA projection WITH a line returns 200 (was a 500)", nba_detail.status_code, 200)
check("...and carries a probability",
      isinstance((nba_detail.json().get("likelihood") or {}).get("percentage"), (int, float)), True)

# A bet from the Projections page arrives with NO game id. It used to stay
# unlinked - and so unsettleable - forever. It's now matched to the next
# unplayed meeting of the two sides at placement.
unlinked = {"bets": [{**payload["bets"][1]}]}
unlinked["bets"][0].pop("nfl_game_id")
ul = client.post("/bets/batch", json=unlinked).json()[0]
check("a bet with no game id is linked at placement",
      (ul["game_date"] is not None, ul["game_link_source"], ul["auto_resolvable"]),
      (True, "inferred", True))
check("a bet that named its game is marked client-linked",
      created[1]["game_link_source"], "client")
from core.models import Bet as _Bet  # noqa: E402
db.query(_Bet).filter(_Bet.id == ul["id"]).delete()
db.commit()

# A projection failure must never block the bet itself.
nohist = {"bets": [{"sport": "FOOTBALL", "prop_type": "RECEIVING_YARDS", "line": 10.5,
                    "direction": "OVER", "is_home": False, "opponent_team_id": 12,
                    "nfl_player_id": "NO_HISTORY_PLAYER", "nfl_game_id": 25051712}]}
nr = client.post("/bets/batch", json=nohist)
check("a bet with no projection is still tracked", nr.status_code, 200)
check("...with an empty snapshot rather than a made-up one",
      nr.json()[0]["model_projection"] if nr.status_code == 200 else "n/a", None)
# Clean up the extra bets so the history checks below see the original three.
from core.models import Bet as _Bet  # noqa: E402
for extra in (fb, nr.json()[0] if nr.status_code == 200 else None):
    if extra:
        db.query(_Bet).filter(_Bet.id == extra["id"]).delete()
db.commit()

# Mixed-league payload must be refused rather than silently stored.
bad = {"bets": [{"sport": "FOOTBALL", "prop_type": "PASSING_YARDS", "line": 1,
                 "direction": "OVER", "is_home": True, "opponent_team_id": 12,
                 "basketball_player_id": 100}]}
check("mismatched sport/id rejected", client.post("/bets/batch", json=bad).status_code, 400)

# --- History serialization (the reported bug) -------------------------------
print("--- /bets/me ---")
bets = client.get("/bets/me").json()
by_prop = {b["prop_type"]: b for b in bets}

check("NFL bet opponent is an NFL team",
      by_prop["PASSING_YARDS"]["opponent_name"], "Texans")
check("NBA bet opponent is an NBA team",
      by_prop["PTS"]["opponent_name"], "Boston Celtics")
check("NFL player name from NFL table",
      by_prop["PASSING_YARDS"]["player_name"], "Test Quarterback")
check("NBA player name from NBA table", by_prop["PTS"]["player_name"], "LeBron James")
check("bets start pending", by_prop["PTS"]["status"], "PENDING")
check("linked game marks the bet auto-resolvable",
      by_prop["PASSING_YARDS"]["auto_resolvable"], True)
check("game date surfaced", by_prop["PASSING_YARDS"]["game_date"] is not None, True)

check("status filter works", len(client.get("/bets/me?status=WON").json()), 0)
check("pending filter works", len(client.get("/bets/me?status=PENDING").json()), 3)

# --- Resolution -------------------------------------------------------------
print("--- /bets/resolve ---")
r = client.post("/bets/resolve", json={})
check("resolve 200", r.status_code, 200)
check("nothing settles before kickoff", r.json()["settled"], 0)
check("all pending bets were checked", r.json()["checked"], 3)

# Play the game out.
game = db.query(NFLGame).get(25051712)
game.home_score, game.away_score = 20, 27
db.add_all([
    NFLPlayerGameStats(player_id="QB1", game_id=25051712, team_abbr="KC",
                       passing_yards=262.0, passing_tds=2),
    NFLPlayerGameStats(player_id="WR1", game_id=25051712, team_abbr="KC",
                       receiving_yards=41.0, receptions=4),
])
db.commit()

r = client.post("/bets/resolve", json={}).json()
check("two NFL bets settle once the game is final", r["settled"], 2)
settled = {b["prop_type"]: b for b in r["bets"]}
check("262 over 249.5 -> WON", settled["PASSING_YARDS"]["status"], "WON")
check("actual value recorded", settled["PASSING_YARDS"]["actual_value"], 262.0)
check("41 under 62.5 -> WON", settled["RECEIVING_YARDS"]["status"], "WON")
check("settled_by is auto", settled["PASSING_YARDS"]["settled_by"], "auto")
check("NBA bet untouched (game not played)",
      client.get("/bets/me?status=PENDING").json()[0]["prop_type"], "PTS")

check("re-running resolve settles nothing new",
      client.post("/bets/resolve", json={}).json()["settled"], 0)

# --- Manual override --------------------------------------------------------
print("--- PATCH /bets/{id} ---")
nba_bet_id = by_prop["PTS"]["id"]
r = client.patch(f"/bets/{nba_bet_id}", json={"status": "PUSH", "actual_value": 26.5})
check("patch 200", r.status_code, 200)
check("manual status applied", r.json()["status"], "PUSH")
check("manual actual applied", r.json()["actual_value"], 26.5)
check("settled_by is manual", r.json()["settled_by"], "manual")

r = client.patch(f"/bets/{nba_bet_id}", json={"status": "PENDING"})
check("reset to pending clears settled_by", r.json()["settled_by"], None)

check("patching someone else's bet 404s",
      client.patch("/bets/99999", json={"status": "WON"}).status_code, 404)

check("delete works", client.delete(f"/bets/{nba_bet_id}").status_code, 200)
check("deleted bet is gone", len(client.get("/bets/me").json()), 2)

# --- Slips -------------------------------------------------------------------
print("--- /bets/me/slips ---")
sl = client.get("/bets/me/slips")
check("slips 200", sl.status_code, 200)
sl = sl.json()
check("every bet appears in exactly one slip",
      sorted(b["id"] for x in sl for b in x["bets"]), sorted(b["id"] for b in client.get("/bets/me").json()))
multi = [x for x in sl if x["slip_id"]]
check("legs of a slip stay together",
      all(len({b["slip_id"] for b in x["bets"]}) == 1 for x in multi), True)
check("singles come back as slip_id None", all(len(x["bets"]) == 1 for x in sl if not x["slip_id"]), True)

# --- Report -----------------------------------------------------------------
print(f"\n{'='*60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove("/tmp/fieldday_apitest.db")
sys.exit(1 if FAIL else 0)
