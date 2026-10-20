"""
Current NBA rosters (database/nba_rosters.py): opening night showed empty
rosters because a roster was "who played for this team in the last three
weeks" - nobody, before the first game.
"""
import os
import sys
import types
from datetime import timedelta

DB = "/tmp/fieldday_nba_rosters.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from core import clock  # noqa: E402
from database import nba_rosters  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = clock.sports_today()
db.add_all([Team(id=18, full_name="New York Knicks", abbreviation="NYK"),
            Team(id=20, full_name="Philadelphia 76ers", abbreviation="PHI"),
            Team(id=31, full_name="Eastern Conf All-Stars", abbreviation="EAST"),
            Player(id=1, full_name="Jalen Brunson"), Player(id=2, full_name="Traded Guy"),
            Player(id=3, full_name="Retired Vet"), Player(id=4, full_name="Joel Embiid")])
# Last season: Traded Guy and Retired Vet played for PHI, Brunson for NYK.
old = Game(id=500, game_date=TODAY - timedelta(days=150), home_team_id=18, away_team_id=20,
           home_team_score=100, away_team_score=99)
opener = Game(id=900, game_date=TODAY, home_team_id=18, away_team_id=20)
db.add_all([old, opener])
for pid, tid in ((1, 18), (2, 20), (3, 20), (4, 20)):
    db.add(PlayerGameStats(player_id=pid, game_id=500, team_id=tid, is_home=tid == 18, minutes_played=30, points=20))
db.commit()
client = TestClient(main.app)

roster = client.get("/matchups/900/roster?league=nba").json()
check("before rosters load: opening night is empty (the bug)",
      (roster["home_players"], roster["away_players"]), ([], []))


class FakeESPN:
    def __init__(self, rosters, fail=()):
        self.rosters, self.fail = rosters, set(fail)

    def get(self, path, **_):
        if path == "/teams":
            return {"sports": [{"leagues": [{"teams": [{"team": {"id": str(t), "abbreviation": a}}
                                                       for t, a in ((18, "NYK"), (20, "PHI"))]}]}]}
        tid = int(path.split("/")[2])
        if tid in self.fail:
            raise RuntimeError("boom")
        return {"athletes": [{"id": str(pid), "fullName": name, "position": {"abbreviation": pos}}
                             for pid, name, pos in self.rosters.get(tid, [])]}


# Partial refresh (PHI failed): nobody's team is cleared.
out = nba_rosters.refresh(db, FakeESPN({18: [(1, "Jalen Brunson", "G"), (2, "Traded Guy", "F")]}, fail={20}), log=lambda *_: None)
check("a failed team means nothing is cleared", (out["failed"], out["cleared"]), (["PHI"], 0))

# Full refresh: Traded Guy moved to NYK, a rookie appears, the retired vet is on no roster.
out = nba_rosters.refresh(db, FakeESPN({
    18: [(1, "Jalen Brunson", "G"), (2, "Traded Guy", "F"), (99, "Rookie Kid", "C")],
    20: [(4, "Joel Embiid", "C")],
}), log=lambda *_: None)
db.expire_all()
check("rookie added, retired vet's team cleared",
      (out["added"], db.get(Player, 99).team_id, db.get(Player, 3).team_id), (1, 18, None))

roster = client.get("/matchups/900/roster?league=nba").json()
home = {p["name"]: p["position"] for p in roster["home_players"]}
away = {p["name"] for p in roster["away_players"]}
check("opening night: current rosters, traded player on his NEW team, with positions",
      (home, away), ({"Jalen Brunson": "G", "Traded Guy": "F", "Rookie Kid": "C"}, {"Joel Embiid"}))

roster = client.get("/matchups/500/roster?league=nba").json()
check("a game already played keeps who actually played",
      sorted(p["name"] for p in roster["away_players"]), ["Joel Embiid", "Retired Vet", "Traded Guy"])

found = {p["name"]: (p["team_abbr"], p["position"]) for p in client.get("/hub/players?league=nba").json()}
check("players directory uses current teams and positions; unrostered players drop off",
      found, {"Jalen Brunson": ("NYK", "G"), "Traded Guy": ("NYK", "F"), "Rookie Kid": ("NYK", "C"),
              "Joel Embiid": ("PHI", "C")})
check("teams list: the 30 clubs only, no All-Star sides",
      [t["abbr"] for t in client.get("/hub/teams?league=nba").json()], ["NYK", "PHI"])

# The odds fetcher matches posted names against the same current rosters
# (opening night: every line was dropped as "not matched to a roster player").
from odds.fetch import _games_and_players  # noqa: E402
games, _name_of, players_for = _games_and_players(db, "nba", TODAY - timedelta(days=1), TODAY + timedelta(days=1))
opener_players = dict(players_for(next(g for g in games if g.id == 900)))
check("odds matching uses current rosters on opening night",
      sorted(opener_players.values()), ["Jalen Brunson", "Joel Embiid", "Rookie Kid", "Traded Guy"])

from basketball.rosters import current_teams  # noqa: E402
from core.bet_linking import _nba_player_team  # noqa: E402
check("one current-team answer: traded player on NYK, rookie on NYK, unrostered vet nowhere",
      (current_teams(db, [2, 99, 3]), _nba_player_team(db, 2)), ({2: 18, 99: 18}, 18))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
