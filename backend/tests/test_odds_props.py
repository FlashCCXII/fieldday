"""
Posted prop lines (odds/): parse the documented event-odds shape, match
events and names strictly, respect the credit reserve, serve the lines on
projections and snapshot them onto bets. Offline - a fake client.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_odds.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core import clock  # noqa: E402
from core.models import Bet, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from odds import fetch, lookup  # noqa: E402
from odds.client import BudgetExhausted, parse_props  # noqa: E402
from odds.matching import index_players, norm  # noqa: E402
from odds.models import PropLine  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- names ---------------------------------------------------------------------------
check("suffix, case, punctuation", norm("Patrick Mahomes II"), norm("patrick mahomes"))
check("periods and accents", norm("D.K. Métcalf"), "dk metcalf")
check("jr dropped", norm("Marvin Harrison Jr."), "marvin harrison")
idx = index_players([(1, "Josh Allen"), (2, "Josh Allen"), (3, "Travis Kelce")])
check("a name shared by two players is never matched", ("josh allen" in idx, idx.get("travis kelce")), (False, 3))

from odds.matching import resolve  # noqa: E402
game = index_players([(10, "Ronald Holland II"), (11, "Cade Cunningham"), (12, "Joshua Palmer"),
                      (13, "Cameron Johnson"), (14, "Cam Thomas"), (15, "Al Horford"), (16, "Alan Smith")])
check("short first name: Ron Holland -> Ronald Holland II", resolve(game, "Ron Holland"), 10)
check("exact still exact", resolve(game, "Cade Cunningham"), 11)
check("Josh -> Joshua", resolve(game, "Josh Palmer"), 12)
check("different last name never matches", resolve(game, "Ron Harper"), None)
check("first names must share a 3+ letter start", (resolve(game, "Al Smith"), resolve(game, "Christian Johnson")), (None, None))
two = index_players([(20, "Joshua Green"), (21, "Josh Green")])
check("two possible players: skipped, not guessed", resolve(two, "Jos Green"), None)

# --- parsing (documented v4 shape) ---------------------------------------------------
NOW = datetime.now(timezone.utc).replace(microsecond=0)
KICK = NOW + timedelta(hours=20)
ODDS = {"id": "ev1", "home_team": "Kansas City Chiefs", "away_team": "Buffalo Bills",
        "commence_time": KICK.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bookmakers": [
            {"key": "prizepicks", "markets": [{"key": "player_reception_yds", "outcomes": [
                {"name": "Over", "description": "Travis Kelce", "price": -137, "point": 64.5},
                {"name": "Under", "description": "Travis Kelce", "price": -137, "point": 64.5},
                {"name": "Over", "description": "Some Practice Squad Guy", "price": -137, "point": 9.5}]}]},
            {"key": "underdog", "markets": [{"key": "player_reception_yds", "outcomes": [
                {"name": "Over", "description": "Travis Kelce", "price": -120, "point": 65.5},
                {"name": "Under", "description": "Travis Kelce", "price": -110, "point": 65.5}]},
                {"key": "player_pass_yds", "outcomes": [
                    {"name": "Over", "description": "Patrick Mahomes II", "price": -115, "point": 262.5}]}]},
        ]}
parsed = sorted(parse_props(ODDS))
check("one row per book/market/player, both prices", [p for p in parsed if p[2] == "Travis Kelce" and p[0] == "prizepicks"],
      [("prizepicks", "player_reception_yds", "Travis Kelce", 64.5, -137, -137)])

# --- fixtures -------------------------------------------------------------------------
Base.metadata.create_all(engine)
db = SessionLocal()
GAME_DAY = clock.et_date(KICK)
db.add_all([
    User(id=1, email="t@example.com", age_confirmed_at=datetime(2026, 1, 1)),
    NFLTeam(id=1, team_abbr="BUF", team_name="Buffalo Bills"),
    NFLTeam(id=2, team_abbr="KC", team_name="Kansas City Chiefs"),
    NFLGame(id=50, game_id_str="g50", season=2026, week=5, game_date=GAME_DAY,
            kickoff_time=KICK.astimezone(clock.ET).strftime("%H:%M"), home_team_abbr="KC", away_team_abbr="BUF"),
    NFLPlayer(id="KELCE", display_name="Travis Kelce", position="TE", team_abbr="KC", roster_season=2026, roster_status="ACT"),
    NFLPlayer(id="MAHOMES", display_name="Patrick Mahomes", position="QB", team_abbr="KC", roster_season=2026, roster_status="ACT"),
])
for i in range(10):
    db.add(NFLGame(id=100 + i, game_id_str=f"h{i}", season=2026, week=1, game_date=GAME_DAY - timedelta(days=7 * (i + 1)),
                   home_team_abbr="KC", away_team_abbr="BUF", home_score=20, away_score=17))
    db.add(NFLPlayerGameStats(player_id="KELCE", game_id=100 + i, team_abbr="KC", receiving_yards=60.0 + i,
                              receptions=6, targets=8, offense_snaps=55))
db.commit()


class FakeClient:
    def __init__(self, remaining=500):
        self.remaining, self.calls, self.spent_this_run = remaining, [], 0

    def events(self, sport):
        later = dict(ODDS, id="ev2", commence_time=(NOW + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        return [ODDS, later]

    def event_odds(self, sport, event_id, markets, regions):
        self.calls.append((event_id, tuple(markets), tuple(regions)))
        self.remaining -= len(markets) * len(regions)
        return ODDS


fc = FakeClient()
s = fetch.fetch_league(db, fc, "nfl", 30, ["RECEIVING_YARDS", "PASSING_YARDS"], ["us_dfs"], 40, now=NOW, log=lambda *_: None)
check("only games inside the window are paid for", [c[0] for c in fc.calls], ["ev1"])
check("lines stored, unknown name skipped not guessed", (s["lines"], s["unmatched_players"]), (3, 1))
check("'Patrick Mahomes II' matched to Patrick Mahomes",
      db.query(PropLine).filter_by(subject_ref="MAHOMES", market="PASSING_YARDS").one().line, 262.5)

try:
    fetch.fetch_league(db, FakeClient(remaining=41), "nfl", 30, ["RECEIVING_YARDS", "PASSING_YARDS"], ["us_dfs"], 40,
                       now=NOW, log=lambda *_: None)
    check("reserve stops the run before spending", "spent", "stopped")
except BudgetExhausted:
    check("reserve stops the run before spending", "stopped", "stopped")

# --- all-week fetching -------------------------------------------------------------------
db.add(NFLGame(id=51, game_id_str="g51", season=2026, week=6, game_date=clock.et_date(NOW + timedelta(days=5)),
               kickoff_time=(NOW + timedelta(days=5)).astimezone(clock.ET).strftime("%H:%M"),
               home_team_abbr="KC", away_team_abbr="BUF"))
db.commit()
fc = FakeClient()
s = fetch.fetch_league(db, fc, "nfl", 168, ["RECEIVING_YARDS", "PASSING_YARDS"], ["us_dfs"], 40, now=NOW,
                       log=lambda *_: None, min_age_hours=20)
check("a 7-day window fetches later games too, soonest first; recent game skipped",
      ([c[0] for c in fc.calls], s["skipped_recent"]), (["ev2"], 1))
fc = FakeClient(remaining=200)
s = fetch.fetch_league(db, fc, "nfl", 168, ["RECEIVING_YARDS", "PASSING_YARDS"], ["us_dfs"], 40, now=NOW,
                       log=lambda *_: None, daily_need=12, reset_day=NOW.day)   # ~30 days to cover
check("pacing: early fetch skipped when game days need the credits, game day still fetched",
      ([c[0] for c in fc.calls], s["skipped_pace"]), (["ev1"], 1))
check("days left in the quota cycle", fetch.days_left_in_cycle(datetime(2026, 10, 7, tzinfo=timezone.utc), 1), 25)
# Back to the one-game fixture for the read-side checks below.
db.query(PropLine).filter(PropLine.game_ref == "51").delete()
db.query(NFLGame).filter(NFLGame.id == 51).delete()
db.commit()

# --- read side -------------------------------------------------------------------------
L = lookup.lines_for(db, "nfl", "KELCE", "RECEIVING_YARDS", now=NOW)
check("preferred book first (PrizePicks, then Underdog)", [(x["book"], x["line"]) for x in L],
      [("prizepicks", 64.5), ("underdog", 65.5)])
check("after kickoff the pre-game line isn't served",
      lookup.lines_for(db, "nfl", "KELCE", "RECEIVING_YARDS", now=KICK + timedelta(minutes=1)), [])
check("stale fetch isn't served",
      lookup.lines_for(db, "nfl", "KELCE", "RECEIVING_YARDS", now=NOW + timedelta(hours=73)), [])

main.app.dependency_overrides[main.get_current_user] = lambda: db.query(User).get(1)
client = TestClient(main.app)
r = client.post("/nfl/projections/player?player_id=KELCE&opponent_team_id=1&prop_type=RECEIVING_YARDS&is_home=true").json()
check("projection carries the posted lines", [x["book_name"] for x in r.get("market_lines", [])], ["PrizePicks", "Underdog"])

b = client.post("/bets/batch", json={"bets": [{
    "sport": "FOOTBALL", "prop_type": "RECEIVING_YARDS", "line": 64.5, "direction": "OVER", "is_home": True,
    "opponent_team_id": 1, "nfl_player_id": "KELCE", "nfl_game_id": 50}]}).json()[0]
check("bet snapshots the posted line and book", (b["market_line"], b["market_book"]), (64.5, "prizepicks"))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
