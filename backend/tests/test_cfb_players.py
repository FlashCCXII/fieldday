"""CFB player props (Dec 2026): CFBD /games/players box scores -> league tables -> props."""
import os
import sys
from datetime import date, timedelta

DB = "/tmp/fieldday_cfb_players.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from gamelines import cfb_source as src  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def box(game_id, qb_yds=250, rb_car=18, wr_rec=7, wr_present=True):
    home_cats = [
        {"name": "passing", "types": [{"name": "C/ATT", "athletes": [{"id": "1", "name": "Q Back", "stat": "20/31"},
                                                                    {"id": "-999", "name": "Team", "stat": "20/31"}]},
                                     {"name": "YDS", "athletes": [{"id": "1", "name": "Q Back", "stat": str(qb_yds)}]},
                                     {"name": "TD", "athletes": [{"id": "1", "name": "Q Back", "stat": "2"}]},
                                     {"name": "INT", "athletes": [{"id": "1", "name": "Q Back", "stat": "--"}]}]},
        {"name": "rushing", "types": [{"name": "CAR", "athletes": [{"id": "2", "name": "R Back", "stat": str(rb_car)},
                                                                  {"id": "1", "name": "Q Back", "stat": "4"}]},
                                     {"name": "YDS", "athletes": [{"id": "2", "name": "R Back", "stat": "95"},
                                                                  {"id": "1", "name": "Q Back", "stat": "12"}]}]},
    ]
    if wr_present:
        home_cats.append({"name": "receiving", "types": [
            {"name": "REC", "athletes": [{"id": "3", "name": "W Out", "stat": str(wr_rec)}]},
            {"name": "YDS", "athletes": [{"id": "3", "name": "W Out", "stat": "88"}]}]})
    else:                                    # a 0-catch day: he only shows up on special teams
        home_cats.append({"name": "kickReturns", "types": [{"name": "NO", "athletes": [{"id": "3", "name": "W Out", "stat": "1"}]}]})
    return {"id": game_id, "teams": [
        {"team": "Home U", "homeAway": "home", "points": 31, "categories": home_cats},
        {"team": "Away St", "homeAway": "away", "points": 17, "categories": [
            {"name": "kicking", "types": [{"name": "FG", "athletes": [{"id": "9", "name": "K Icker", "stat": "1/2"}]},
                                          {"name": "XP", "athletes": [{"id": "9", "name": "K Icker", "stat": "2/2"}]}]}]}]}


parsed = src.parse_player_stats([box(501)])
home = parsed[0]["sides"][0]["players"]
check("C/ATT splits; '--' is skipped; team totals (negative ids) dropped",
      (home["1"]["stats"].get("passCmp"), home["1"]["stats"].get("passAtt"), "passInt" in home["1"]["stats"], "-999" in home),
      (20.0, 31.0, False, False))
check("positions read off usage", [src.infer_position(home[i]["stats"]) for i in ("1", "2", "3")], ["QB", "RB", "WR"])
check("a kicker's FG and XP split too", parsed[0]["sides"][1]["players"]["9"]["stats"], {"fgMade": 1.0, "fgAtt": 2.0,
                                                                                       "xpMade": 2.0, "xpAtt": 2.0})

# --- the seeder -------------------------------------------------------------------------------
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database import cfb_seeder  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([LeagueTeam(id=1, league="cfb", ext_id="10", name="Home U", abbr="HOM"),
            LeagueTeam(id=2, league="cfb", ext_id="20", name="Away St", abbr="AWY")])
d0 = date.today() - timedelta(days=70)
for wk in range(1, 9):
    db.add(LeagueGame(id=wk, league="cfb", ext_id=str(500 + wk), season=2026, week=wk, season_type="regular",
                      game_date=d0 + timedelta(days=7 * wk), home_team_id=1, away_team_id=2, home_score=31,
                      away_score=17, completed=True))
db.add(LeagueGame(id=99, league="cfb", ext_id="599", season=2026, week=9, season_type="regular",
                  game_date=date.today() + timedelta(days=3), home_team_id=1, away_team_id=2, completed=False))
db.commit()


class FakeCFBD:
    def __init__(self):
        self.calls = 0

    def get(self, path, **params):
        self.calls += 1
        assert path == "/games/players"
        wk = params["week"]
        return [box(500 + wk, qb_yds=200 + 10 * wk, wr_present=wk != 4)]


client = FakeCFBD()
res = cfb_seeder.seed_player_stats(db, client, 2026, log=lambda *_: None)
check("one CFBD call per week with finished games", (client.calls, res["weeks"]), (8, 8))
qb = db.query(LeaguePlayer).filter_by(league="cfb", ext_id="1").one()
wr = db.query(LeaguePlayer).filter_by(league="cfb", ext_id="3").one()
check("players stored with positions read off usage", (qb.position, wr.position, qb.team_id), ("QB", "WR", 1))
wk4 = db.query(LeaguePlayerGameStat).filter_by(league="cfb", game_id=4, player_id=wr.id).one()
check("a 0-catch game counts as 0, not missing", (wk4.stats.get("rec"), wk4.stats.get("recYds")), (0.0, 0.0))
check("usage = attempts + carries + catches", db.query(LeaguePlayerGameStat).filter_by(game_id=1, player_id=qb.id).one().usage,
      31.0 + 4.0)
again = cfb_seeder.seed_player_stats(db, FakeCFBD(), 2026, log=lambda *_: None)
check("resumable: nothing re-fetched once stored", again["weeks"], 0)


class FlakyCFBD(FakeCFBD):
    def get(self, path, **params):
        if params.get("week") == 9:
            raise TimeoutError("CFBD read timed out")
        return super().get(path, **params)


db.add(LeagueGame(id=50, league="cfb", ext_id="509", season=2026, week=9, season_type="regular",
                  game_date=d0 + timedelta(days=63), home_team_id=1, away_team_id=2, home_score=20, away_score=10,
                  completed=True))
db.commit()
flaky = cfb_seeder.seed_player_stats(db, FlakyCFBD(), 2026, log=lambda *_: None)
check("a week that times out is skipped and reported, not fatal", flaky["skipped"], ["regular 9"])

# --- official positions: CFBD's roster wins over usage ------------------------------------------
check("roster parse: skill spots mapped, ATH skipped, others kept",
      src.parse_roster([{"id": "1", "position": "QB"}, {"id": "2", "position": "FB"}, {"id": "3", "position": "ATH"},
                        {"id": "4", "position": "LB"}]), {"1": "QB", "2": "RB", "4": "LB"})
check("reconcile: roster first, usage only fills a gap", (src.reconcile("TE", "WR"), src.reconcile(None, "WR")), ("TE", "WR"))


class RosterCFBD:
    calls = 0

    def get(self, path, **params):
        RosterCFBD.calls += 1
        assert path == "/roster"
        return [{"id": "3", "position": "TE"}, {"id": "2", "position": "RB"}]


pos = cfb_seeder.seed_positions(db, RosterCFBD(), 2026, log=lambda *_: None)
db.refresh(wr)
check("the roster corrects a usage guess (WR -> TE) and counts it", (wr.position, pos["conflicts"]), ("TE", 1))
check("a player the roster doesn't list keeps his usage position", qb.position, "QB")

# --- props ------------------------------------------------------------------------------------
from gamelines import props  # noqa: E402

check("QB markets: passing + rushing", "PASSING_YARDS" in props.markets_for("cfb", "QB") and
      "RUSHING_YARDS" in props.markets_for("cfb", "QB"), True)
check("WR/TE markets: receiving only", props.markets_for("cfb", "TE"), ["RECEIVING_YARDS", "RECEPTIONS"])
p = props.project(db, "cfb", qb.id, "PASSING_YARDS", 2)
check("projection from his last 10 games, recent weighted up (mean 245 -> ~254)", (p["games"], 245 < p["mean"] < 265), (8, True))
w = props.project(db, "cfb", wr.id, "RECEPTIONS", 2)
check("the 0-catch week pulls the receiver's average down", round(w["recent_avg"], 2), round((7 * 7 + 0) / 8, 2))
game = db.get(LeagueGame, 99)
r = props.roster(db, "cfb", game, 1, True)
check("roster groups and primary flags", sorted((x["position_group"], x["is_primary"]) for x in r),
      [("passer", True), ("receiver", True), ("rusher", True)])
w2 = props.project(db, "cfb", wr.id, "RECEPTIONS", 2)
check("0-catch games still count after the position changed (filled at projection time)", w2["games"], 8)

# --- the time budget ----------------------------------------------------------------------------
db.add(LeagueGame(id=51, league="cfb", ext_id="510", season=2026, week=10, season_type="regular",
                  game_date=d0 + timedelta(days=64), home_team_id=1, away_team_id=2, home_score=20, away_score=10,
                  completed=True))
db.commit()
late = cfb_seeder.seed_player_stats(db, FakeCFBD(), 2026, log=lambda *_: None, deadline=0)
check("past the deadline: no new week starts, and it says so", (late["weeks"], late["out_of_time"]), (0, True))
db.delete(db.get(LeagueGame, 51))
db.commit()

# --- current teams from CFBD's roster (old players drop off) ------------------------------------
db.add(LeagueTeam(id=3, league="cfb", ext_id="30", name="FCS Tech", abbr="FCS"))
db.add(LeagueGame(id=70, league="cfb", ext_id="700", season=2025, week=5, season_type="regular",
                  game_date=d0 - timedelta(days=300), home_team_id=1, away_team_id=2, home_score=24, away_score=21,
                  completed=True))
gone = LeaguePlayer(league="cfb", ext_id="70", name="Old Grad", position="RB", team_id=1)
moved = LeaguePlayer(league="cfb", ext_id="71", name="Portal Guy", position="WR", team_id=2)
fcs = LeaguePlayer(league="cfb", ext_id="72", name="FCS Kid", position="RB", team_id=3)
db.add_all([gone, moved, fcs])
db.flush()
for pl, tid in ((gone, 1), (moved, 2)):
    db.add(LeaguePlayerGameStat(league="cfb", game_id=70, player_id=pl.id, team_id=tid, usage=15,
                                stats={"rushAtt": 15.0, "rushYds": 80.0, "rec": 3.0, "recYds": 30.0}))
db.commit()
before = {x["id"] for x in props.roster(db, "cfb", game, 1, True)}
check("before: a player whose last game was last season still shows on the roster", gone.id in before, True)

payload = [{"id": "1", "team": "Away St", "position": "QB"},       # played for Home U this season: box score wins
           {"id": "71", "team": "home u", "position": "WR"},       # transferred in: on the new school's roster
           {"id": "3", "team": "Home U", "position": "TE"},
           {"id": "99", "team": "Somewhere Else", "position": "QB"}]
thin = cfb_seeder.seed_current_teams(db, payload, 2026, log=lambda *_: None)
check("a thin roster answer changes nothing", (thin["skipped"], db.get(LeaguePlayer, gone.id).team_id), (True, 1))
cfb_seeder.MIN_ROSTER_PLAYERS, cfb_seeder.MIN_ROSTER_TEAMS = 1, 1
res = cfb_seeder.seed_current_teams(db, payload, 2026, log=lambda *_: None)
teams_now = {p.ext_id: p.team_id for p in db.query(LeaguePlayer).filter(LeaguePlayer.league == "cfb")}
check("current teams: box score wins, transfer moves, departed cleared, FCS untouched",
      (teams_now["1"], teams_now["71"], teams_now["70"], teams_now["72"], teams_now["2"]), (1, 1, None, 3, 1))
check("counts and the unmatched school", (res["moved"], res["cleared"], res["unmapped"]), (1, 1, ["Somewhere Else"]))
after = {x["id"] for x in props.roster(db, "cfb", game, 1, True)}
check("after: the departed player is off the roster, the transfer is on it", (gone.id in after, moved.id in after),
      (False, True))
check("a player cleared off every roster isn't in the directory either",
      db.query(LeaguePlayer).filter(LeaguePlayer.league == "cfb", LeaguePlayer.team_id.isnot(None),
                                    LeaguePlayer.ext_id == "70").count(), 0)

from core import leagues  # noqa: E402

check("CFB now offers player markets", leagues.get("cfb").has_player_markets, True)
db.close()
print(f"\n{'=' * 60}")
for n, g, w_ in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w_!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
