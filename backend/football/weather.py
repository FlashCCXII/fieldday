"""
Game-time weather FORECASTS for upcoming NFL games (Dec 2026).

The gap: the wind adjustment (core/environment.wind_factor, tested and
shipped Sept 2026) reads `nfl_games.wind`, and nflverse fills that only after
a game is played. So live projections never saw weather. On 26 Nov, KC @ BUF
was played in heavy wind and rain: Allen was projected 248 passing yards and
threw 81, and Mahomes was projected 246 and threw 174, with no weather input.

This writes a forecast onto upcoming outdoor games: forecast_wind (mph,
sustained, averaged over kickoff to +3h), forecast_precip (% chance, the
highest hour), forecast_summary, forecast_at. The engine uses forecast_wind
LIVE only. Backtests keep reading the game-time `wind` they were tested on.
Rain is stored, not applied: it has no tested effect yet.

Source: the US National Weather Service API (api.weather.gov). It's open data,
"free to use for any purpose", and needs no key, only a User-Agent that
identifies the app. Open-Meteo's free tier was ruled out: it's non-commercial
only. NWS covers US stadiums for the next ~7 days. International games and
roofed stadiums get no forecast (no wind there to model).

    python -m football.weather          # refresh upcoming games (the snapshot runs do this first)
"""
import json
import os
import urllib.request
from datetime import datetime, time, timedelta, timezone
from typing import Callable, Optional
from zoneinfo import ZoneInfo

API = "https://api.weather.gov"
USER_AGENT = os.getenv("NWS_USER_AGENT", "FieldDay/1.0 (fielddayplays.com)")
GAME_HOURS = 3
HORIZON_DAYS = 7
ET = ZoneInfo("America/New_York")

# Open-air home stadiums only (lat, lon). Domes and retractable roofs (ARI, ATL,
# DAL, DET, HOU, IND, LAC, LAR, LV, MIN, NO) are left out on purpose: even with
# the roof open, the bowl is sheltered, and the roof call is made on game day.
OUTDOOR_STADIUMS = {
    "BAL": (39.2780, -76.6227), "BUF": (42.7738, -78.7870), "CAR": (35.2258, -80.8528),
    "CHI": (41.8623, -87.6167), "CIN": (39.0955, -84.5161), "CLE": (41.5061, -81.6995),
    "DEN": (39.7439, -105.0201), "GB": (44.5013, -88.0622), "JAX": (30.3239, -81.6373),
    "KC": (39.0489, -94.4839), "MIA": (25.9580, -80.2389), "NE": (42.0909, -71.2643),
    "NYG": (40.8135, -74.0745), "NYJ": (40.8135, -74.0745), "PHI": (39.9008, -75.1675),
    "PIT": (40.4468, -80.0158), "SEA": (47.5952, -122.3316), "SF": (37.4030, -121.9700),
    "TB": (27.9759, -82.5033), "TEN": (36.1665, -86.7713), "WAS": (38.9078, -76.8645),
}


def kickoff_utc(game) -> Optional[datetime]:
    """Kickoff from the schedule's date + Eastern time; noon ET if no time is on file."""
    if game.game_date is None:
        return None
    d = game.game_date.date() if isinstance(game.game_date, datetime) else game.game_date
    t = time(12, 0)
    if game.kickoff_time and ":" in game.kickoff_time:
        try:
            h, m = game.kickoff_time.split(":")[:2]
            t = time(int(h), int(m))
        except ValueError:
            pass
    return datetime.combine(d, t, tzinfo=ET).astimezone(timezone.utc)


def site_for(game):
    """(lat, lon) to forecast, or None: roofed, neutral-site or unknown venue."""
    if (game.roof or "").lower() in ("dome", "closed", "open", "retractable"):
        return None
    if (getattr(game, "location", None) or "").lower() == "neutral":
        return None
    if getattr(game, "location", None) is None and (game.kickoff_time or "") < "12:00" and game.kickoff_time:
        return None                    # a morning ET kickoff is a European game
    return OUTDOOR_STADIUMS.get(game.home_team_abbr)


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def mph(text) -> Optional[float]:
    """NWS windSpeed: "12 mph" or "10 to 15 mph" -> 12.0 / 12.5."""
    if text is None:
        return None
    if isinstance(text, dict):            # the forecast_wind_speed_qv format: {"unitCode", "value"}
        v = text.get("value")
        if v is None:
            return None
        return float(v) * 0.621371 if "km_h" in (text.get("unitCode") or "") else float(v)
    if isinstance(text, (int, float)):
        return float(text)
    nums = [float(x) for x in str(text).replace("mph", " ").replace("to", " ").split() if x.replace(".", "").isdigit()]
    return sum(nums) / len(nums) if nums else None


def summarize(periods, start: datetime, hours: int = GAME_HOURS) -> Optional[dict]:
    """Average wind, top rain chance and the kickoff hour's wording over [start, start + hours)."""
    end = start + timedelta(hours=hours)
    winds, rain, words = [], [], None
    for p in periods:
        a = datetime.fromisoformat(p["startTime"])
        b = datetime.fromisoformat(p["endTime"])
        if b <= start or a >= end:
            continue
        w = mph(p.get("windSpeed"))
        if w is not None:
            winds.append(w)
        pop = (p.get("probabilityOfPrecipitation") or {}).get("value")
        if pop is not None:
            rain.append(int(pop))
        words = words or p.get("shortForecast")
    if not winds:
        return None
    return {"wind": round(sum(winds) / len(winds), 1), "precip": max(rain) if rain else None, "summary": words}


def forecast(lat: float, lon: float, start: datetime, get: Callable[[str], dict] = _get) -> Optional[dict]:
    point = get(f"{API}/points/{lat:.4f},{lon:.4f}")
    url = (point.get("properties") or {}).get("forecastHourly")
    if not url:
        return None
    periods = (get(url).get("properties") or {}).get("periods") or []
    return summarize(periods, start)


def refresh(db, now: Optional[datetime] = None, get: Callable[[str], dict] = _get, log=print) -> dict:
    """Forecast every upcoming outdoor NFL game within the NWS horizon. Never raises per game."""
    from football.models import NFLGame
    now = now or datetime.now(timezone.utc)
    games = (db.query(NFLGame).filter(NFLGame.home_score.is_(None),
                                      NFLGame.game_date >= (now - timedelta(days=1)).date(),
                                      NFLGame.game_date <= (now + timedelta(days=HORIZON_DAYS)).date()).all())
    done = skipped = failed = 0
    for g in games:
        kick = kickoff_utc(g)
        site = site_for(g)
        if kick is None or site is None or kick < now:
            skipped += 1
            continue
        try:
            f = forecast(*site, kick, get=get)
        except Exception as exc:  # noqa: BLE001 - one bad lookup never stops the rest
            failed += 1
            log(f"  weather {g.away_team_abbr} @ {g.home_team_abbr}: {type(exc).__name__}: {exc}")
            continue
        if not f:
            skipped += 1
            continue
        g.forecast_wind, g.forecast_precip, g.forecast_summary = f["wind"], f["precip"], f["summary"]
        g.forecast_at = now
        done += 1
    db.commit()
    log(f"[nfl] weather: {done} forecast, {skipped} skipped (roofed, neutral, past or out of range), {failed} failed")
    return {"forecast": done, "skipped": skipped, "failed": failed}


def live_wind(game) -> Optional[float]:
    """Game-time wind if nflverse has it, else the forecast. LIVE use only."""
    if game is None:
        return None
    return game.wind if game.wind is not None else getattr(game, "forecast_wind", None)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from database.db_updater import SessionLocal
    s = SessionLocal()
    try:
        refresh(s)
    finally:
        s.close()
