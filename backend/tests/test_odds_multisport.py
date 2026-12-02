"""
Lines beyond the NFL: NHL/MLB player props and spreads/totals for the
league-generic sports, served on their projections and feeding trends.
Offline - a fake client in the documented v4 shapes.
"""
import os
import sys
import types
from datetime import datetime, timedelta, timezone

DB = "/tmp/fieldday_odds_multi.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402,F401
from core import clock  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402
from hub import discovery  # noqa: E402
from odds import fetch, lookup, markets as mk  # noqa: E402
from odds.matching import team_names_match  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- loose TEAM matching (never used for player names) ------------------------------------------------
check("abbreviated club name", team_names_match("Man City", "Manchester City"), True)
check("club words", team_names_match("Arsenal", "Arsenal FC"), True)
check("short form", team_names_match("Bayern", "Bayern Munich"), True)
check("different clubs", team_names_match("Man United", "Manchester City"), False)
check("initialisms aren't guessed", team_names_match("OM", "Olympique Marseille"), False)
# ESPN's short names (ours) vs the books' full names, as the Odds refresh log printed them.
for ours, theirs in [("Barça", "Barcelona"), ("HSV", "Hamburger SV"), ("M'gladbach", "Borussia Monchengladbach"),
                     ("PSG", "Paris Saint Germain"), ("Stade Rennais", "Rennes"), ("Shaktar", "Shakhtar Donetsk"),
                     ("PAE AEK", "AEK Athens"), ("Sporting CP", "Sporting Lisbon"), ("Sl. Bratislava", "ŠK Slovan Bratislava")]:
    check(f"alias {ours} ~ {theirs}", team_names_match(ours, theirs), True)


def _pick(event, games):
    from odds.matching import match_event
    g = match_event(event, games, lambda g, side: getattr(g, side), lambda ts: None, loose=True)
    return g.id if g else None


# "Paris FC" is a prefix of "Paris Saint Germain", so only both sides + the date keep them apart.
_games = [types.SimpleNamespace(id=i, home=h, away=a, game_date=None) for i, h, a in
          [("psg-tfc", "Toulouse", "PSG"), ("pfc-lens", "RC Lens", "Paris FC"), ("pfc-psg", "PSG", "Paris FC")]]
check("PSG away at Toulouse", _pick({"home_team": "Toulouse", "away_team": "Paris Saint Germain"}, _games), "psg-tfc")
check("Paris derby", _pick({"home_team": "Paris Saint Germain", "away_team": "Paris FC"}, _games), "pfc-psg")
check("Paris FC at Lens untouched", _pick({"home_team": "Lens", "away_team": "Paris FC"}, _games), "pfc-lens")
check("sports and leagues registered", (mk.ODDS_SPORT["nhl"], mk.ODDS_SPORT["epl"]), ("icehockey_nhl", "soccer_epl"))

Base.metadata.create_all(engine)
db = SessionLocal()
NOW = datetime.now(timezone.utc).replace(microsecond=0)
KICK = NOW + timedelta(hours=10)
TODAY = clock.sports_today()
bos = LeagueTeam(league="nhl", ext_id="6", name="Boston Bruins", abbr="BOS")
tor = LeagueTeam(league="nhl", ext_id="10", name="Toronto Maple Leafs", abbr="TOR")
ars = LeagueTeam(league="epl", ext_id="57", name="Arsenal", abbr="ARS")
mci = LeagueTeam(league="epl", ext_id="65", name="Man City", abbr="MCI")
db.add_all([bos, tor, ars, mci])
db.flush()
up = LeagueGame(league="nhl", ext_id="g1", season=2026, season_type="regular", game_date=clock.et_date(KICK),
                start_time=KICK.replace(tzinfo=None), home_team_id=bos.id, away_team_id=tor.id)
soc = LeagueGame(league="epl", ext_id="s1", season=2026, season_type="regular", game_date=clock.et_date(KICK),
                 start_time=KICK.replace(tzinfo=None), home_team_id=ars.id, away_team_id=mci.id)
db.add_all([up, soc])
pasta = LeaguePlayer(league="nhl", ext_id="100", name="David Pastrnak", position="R", team_id=bos.id)
db.add(pasta)
db.flush()
for i in range(10):
    g = LeagueGame(league="nhl", ext_id=f"h{i}", season=2026, season_type="regular",
                   game_date=TODAY - timedelta(days=20 - 2 * i), home_team_id=bos.id, away_team_id=tor.id,
                   home_score=3, away_score=2, completed=True)
    db.add(g)
    db.flush()
    db.add(LeaguePlayerGameStat(league="nhl", game_id=g.id, player_id=pasta.id, team_id=bos.id, usage=20,
                                stats={"sog": 6, "goals": 1, "assists": 1, "points": 2}))
db.commit()


class FakeClient:
    def __init__(self):
        self.remaining, self.spent_this_run, self.calls = 500, 0, []

    def events(self, sport):
        return [{"id": "e1", "home_team": "Boston Bruins", "away_team": "Toronto Maple Leafs",
                 "commence_time": KICK.strftime("%Y-%m-%dT%H:%M:%SZ")}]

    def event_odds(self, sport, event_id, markets, regions):
        self.calls.append((sport, tuple(markets)))
        return {"bookmakers": [{"key": "prizepicks", "markets": [{"key": "player_shots_on_goal", "outcomes": [
            {"name": "Over", "description": "David Pastrnak", "price": -120, "point": 3.5},
            {"name": "Under", "description": "David Pastrnak", "price": -110, "point": 3.5}]}]}]}

    def odds(self, sport, markets, regions):
        self.calls.append((sport, "featured"))
        if sport == "icehockey_nhl":
            return [{"home_team": "Boston Bruins", "away_team": "Toronto Maple Leafs",
                     "commence_time": KICK.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "bookmakers": [{"key": "dk", "markets": [
                         {"key": "spreads", "outcomes": [{"name": "Boston Bruins", "point": -1.5},
                                                         {"name": "Toronto Maple Leafs", "point": 1.5}]},
                         {"key": "totals", "outcomes": [{"name": "Over", "point": 6.5}, {"name": "Under", "point": 6.5}]}]}]}]
        return [{"home_team": "Arsenal FC", "away_team": "Manchester City",
                 "commence_time": KICK.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "bookmakers": [{"key": "dk", "markets": [
                     {"key": "totals", "outcomes": [{"name": "Over", "point": 2.5}, {"name": "Under", "point": 2.5}]}]}]}]


fc = FakeClient()
s = fetch.fetch_league(db, fc, "nhl", 48, list(mk.DEFAULT_MARKETS["nhl"]), ["us_dfs"], 40, now=NOW, log=lambda *_: None)
check("NHL props fetched with the NHL sport key and markets",
      (fc.calls[0][0], "player_shots_on_goal" in fc.calls[0][1], s["lines"]), ("icehockey_nhl", True, 1))
check("served for an NHL player (generic games count as upcoming)",
      [(x["book"], x["line"]) for x in lookup.lines_for(db, "nhl", pasta.id, "SHOTS_ON_GOAL", now=NOW)],
      [("prizepicks", 3.5)])

fetch.fetch_game_lines(db, fc, "nhl", 40, now=NOW, log=lambda *_: None)
fetch.fetch_game_lines(db, fc, "epl", 40, now=NOW, log=lambda *_: None)
db.refresh(up)
db.refresh(soc)
check("NHL: total stored, the fixed +-1.5 puck line is not a margin", (up.market_home_margin, up.market_total), (None, 6.5))
check("soccer matched despite 'Man City' / 'Manchester City'; total only", (soc.market_home_margin, soc.market_total),
      (None, 2.5))

tr = discovery.trends(db, "nhl")
item = next((t for t in tr["items"] if t["player_id"] == pasta.id), None)
check("NHL trend: 10/10 over 3.5 shots, model number beside it",
      (item and item["overs"], item and item["games"], item and item["projection"] is not None, item and item["context"]["clean"]),
      (10, 10, True, None))

# --- fetch window per league: daily sports 72h, NFL the full week --------------------------------
from odds import markets as _mk  # noqa: E402
check("daily sports capped at 72h, NFL keeps the week",
      {lg: _mk.horizon_hours(lg, 168) for lg in ("nfl", "nba", "wnba", "nhl", "mlb")},
      {"nfl": 168, "nba": 72, "wnba": 72, "nhl": 72, "mlb": 72})
check("a shorter run window is never widened", _mk.horizon_hours("nba", 24), 24)
os.environ["ODDS_DAILY_SPORT_HOURS"] = "48"
check("ODDS_DAILY_SPORT_HOURS overrides the cap", _mk.horizon_hours("nhl", 168), 48)
del os.environ["ODDS_DAILY_SPORT_HOURS"]

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
