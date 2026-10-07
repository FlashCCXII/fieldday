"""
Soccer fixtures and results from football-data.org (v4). Free tier: the big
European leagues, the Champions League, World Cup and Euros; 10 requests a
minute; needs a free key (FOOTBALL_DATA_KEY, sent as X-Auth-Token).

  GET /v4/competitions/{code}/matches?season=YYYY
      matches[]: id, utcDate, status (SCHEDULED/TIMED/IN_PLAY/PAUSED/
      FINISHED/POSTPONED/...), stage, matchday, homeTeam/awayTeam {id, name,
      shortName, tla, crest}, score {duration (REGULAR / EXTRA_TIME /
      PENALTY_SHOOTOUT), fullTime{home,away}, regularTime{home,away} (when
      not REGULAR)}, goals[] (scorer/assist - paid tier only)

Team ids are football-data's and are the SAME across competitions - which is
what lets Barcelona's La Liga and Champions League games rate one team
(gamelines/sports.py, pool).
"""
import os
import time

import requests

BASE = "https://api.football-data.org"

# Our league id -> football-data competition code.
COMPETITIONS = {
    "epl": "PL", "laliga": "PD", "bundesliga": "BL1", "ligue1": "FL1",
    "ucl": "CL", "worldcup": "WC", "euro": "EC",
}
NEUTRAL_STAGES = {"FINAL"}          # finals are at a neutral venue


class FootballDataClient:
    def __init__(self, key=None, session=None, pause: float = 6.5):
        self.key = (key or os.getenv("FOOTBALL_DATA_KEY") or "").strip()
        if not self.key:
            raise RuntimeError("FOOTBALL_DATA_KEY is not set (free key: football-data.org/client/register).")
        self.s = session or requests.Session()
        self.pause = pause          # 10 requests/minute on the free tier

    def get(self, path, **params):
        for attempt in range(3):
            r = self.s.get(BASE + path, params=params, headers={"X-Auth-Token": self.key}, timeout=30)
            if r.status_code == 429:
                time.sleep(15 * (attempt + 1))
                continue
            if r.status_code in (403, 404):
                # Competition/season not in the plan - skip it, don't fail the run.
                return None
            r.raise_for_status()
            time.sleep(self.pause)
            return r.json()
        r.raise_for_status()


def scores(m: dict):
    """(home, away, home_90, away_90, decided_in) - 90' scores only when they differ."""
    sc = m.get("score") or {}
    ft = sc.get("fullTime") or {}
    duration = sc.get("duration") or "REGULAR"
    h, a = ft.get("home"), ft.get("away")
    if duration == "REGULAR":
        return h, a, None, None, "REG"
    rt = sc.get("regularTime") or {}
    return h, a, rt.get("home"), rt.get("away"), {"EXTRA_TIME": "ET", "PENALTY_SHOOTOUT": "PEN"}.get(duration, duration)
