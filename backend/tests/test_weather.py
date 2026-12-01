"""Live weather for NFL games (football/weather.py): NWS forecasts onto upcoming outdoor fixtures (Dec 2026)."""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import availability.models  # noqa: E402,F401
import odds.models  # noqa: E402,F401
from database.base import Base  # noqa: E402
from football import weather  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- parsing ---------------------------------------------------------------------------------
check("'12 mph' and '10 to 15 mph'", (weather.mph("12 mph"), weather.mph("10 to 15 mph"), weather.mph(None)),
      (12.0, 12.5, None))
check("the km/h QuantitativeValue format too", round(weather.mph({"unitCode": "wmoUnit:km_h-1", "value": 40}), 1), 24.9)
k = datetime(2026, 11, 27, 1, 20, tzinfo=timezone.utc)
hour = lambda h, w, pop, txt="Rain": {  # noqa: E731
    "startTime": (k + timedelta(hours=h)).replace(minute=0).isoformat(),
    "endTime": (k + timedelta(hours=h + 1)).replace(minute=0).isoformat(),
    "windSpeed": w, "probabilityOfPrecipitation": {"value": pop}, "shortForecast": txt}
periods = [hour(-3, "5 mph", 0, "Clear"), hour(0, "25 mph", 80), hour(1, "30 mph", 90), hour(2, "20 to 30 mph", 70),
           hour(5, "5 mph", 0, "Clear")]
s = weather.summarize(periods, k)
check("game window only: kickoff to +3h (average wind, top rain chance)", (s["wind"], s["precip"], s["summary"]),
      (26.7, 90, "Rain"))

# --- which games get a forecast -----------------------------------------------------------------
G = lambda **kw: types.SimpleNamespace(**{"roof": "outdoors", "location": "Home", "kickoff_time": "20:20",  # noqa: E731
                                          "home_team_abbr": "BUF", "game_date": date(2026, 11, 26), **kw})
check("outdoor home stadium", weather.site_for(G()), weather.OUTDOOR_STADIUMS["BUF"])
check("dome / closed / retractable: none", [weather.site_for(G(roof=r)) for r in ("dome", "closed", "open")],
      [None, None, None])
check("roofed team with no roof on file: none", weather.site_for(G(roof=None, home_team_abbr="DET")), None)
check("neutral site (international): none", weather.site_for(G(location="Neutral")), None)
check("no location yet, 9:30 ET kickoff (a European game): none", weather.site_for(G(location=None, kickoff_time="09:30")),
      None)
check("kickoff 8:20 pm ET -> UTC", weather.kickoff_utc(G()), datetime(2026, 11, 27, 1, 20, tzinfo=timezone.utc))

# --- refresh writes the forecast; the engine uses it live only ----------------------------------
engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
today = date.today()
db.add_all([NFLTeam(id=1, team_abbr="BUF", team_name="Bills"), NFLTeam(id=2, team_abbr="KC", team_name="Chiefs"),
            NFLPlayer(id="qb", display_name="Bills QB", position="QB", team_abbr="BUF")])
for i in range(8):
    db.add(NFLGame(id=i + 1, game_id_str=f"g{i}", season=2026, week=i + 1, game_date=today - timedelta(days=7 * (8 - i)),
                   home_team_abbr="BUF", away_team_abbr="KC", home_score=24, away_score=20, roof="outdoors"))
    db.add(NFLPlayerGameStats(player_id="qb", game_id=i + 1, team_abbr="BUF", pass_attempts=33, passing_yards=250,
                              pass_completions=21, offense_snaps=64))
db.add(NFLGame(id=99, game_id_str="next", season=2026, week=9, game_date=today + timedelta(days=2), kickoff_time="20:20",
               home_team_abbr="BUF", away_team_abbr="KC", roof="outdoors", location="Home"))
db.add(NFLGame(id=98, game_id_str="dome", season=2026, week=9, game_date=today + timedelta(days=2), kickoff_time="13:00",
               home_team_abbr="DET", away_team_abbr="KC", roof="dome", location="Home"))
db.commit()

calls = []


def fake_get(url):
    calls.append(url)
    if "/points/" in url:
        return {"properties": {"forecastHourly": "https://api.weather.gov/gridpoints/BUF/1,1/forecast/hourly"}}
    start = weather.kickoff_utc(db.get(NFLGame, 99))
    return {"properties": {"periods": [
        {"startTime": (start + timedelta(hours=h)).isoformat(), "endTime": (start + timedelta(hours=h + 1)).isoformat(),
         "windSpeed": "25 mph", "probabilityOfPrecipitation": {"value": 85}, "shortForecast": "Rain"} for h in range(-1, 4)]}}


res = weather.refresh(db, get=fake_get, log=lambda *_: None)
g = db.get(NFLGame, 99)
check("refresh: the outdoor game gets a forecast, the dome doesn't",
      (res["forecast"], g.forecast_wind, g.forecast_precip, db.get(NFLGame, 98).forecast_wind), (1, 25.0, 85, None))
check("the User-Agent names the app, never a personal email", "@" in weather.USER_AGENT, False)


def boom(url):
    raise OSError("down")


check("a failed lookup is logged, never raised", weather.refresh(db, get=boom, log=lambda *_: None)["failed"], 1)

from football import projection_engine as pe  # noqa: E402

live = pe.project_nfl_player_stat(db, "qb", 2, "passing_yards", True)
step = next(s for s in live["breakdown"] if s["key"] == "wind")
check("live: the forecast moves the projection (25 mph -> x0.92) and says so",
      (step["factor"], "forecast" in (step.get("note") or "")), (0.92, True))
g.home_score, g.away_score = 3, 0
db.commit()
from core.request_cache import clear  # noqa: E402
clear(db)
bt = pe.project_nfl_player_stat(db, "qb", 2, "passing_yards", True, as_of=g.game_date)
check("backtest: the forecast is never read (game-time wind only, here none)",
      all(s.get("factor") in (None, 1.0) for s in bt["breakdown"] if s["key"] == "wind"), True)
g.home_score = g.away_score = None
db.commit()
clear(db)

# --- Top Picks: no passing/receiving OVERs in a windy game --------------------------------------
import main  # noqa: E402

orig = main.get_nfl_player_projection
main.get_nfl_player_projection = lambda db_, pid, opp, prop, home, *a, **kw: (
    {"projected_stat": 275.0, "upper_bound": 315.0, "analysis": {"recent_avg": 250.0}} if prop == "PASSING_YARDS" else None)
got = {(p.player_id, p.prop, p.direction) for p in main.get_top_picks(league="nfl", days=8, limit=25, game_id=None, db=db)}
check("25 mph forecast: the passing OVER isn't featured", ("qb", "PASSING_YARDS", "OVER") in got, False)
g.forecast_wind = 8.0
db.commit()
clear(db)
got = {(p.player_id, p.prop, p.direction) for p in main.get_top_picks(league="nfl", days=8, limit=25, game_id=None, db=db)}
check("calm forecast: it is", ("qb", "PASSING_YARDS", "OVER") in got, True)
main.get_nfl_player_projection = orig

db.close()
print(f"\n{'=' * 60}")
for n, g_, w in FAIL:
    print(f"FAIL {n}: got {g_!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
