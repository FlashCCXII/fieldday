"""
MLB data from MLB's public Stats API (statsapi.mlb.com) - no key. Shapes
checked against live responses on 7 Oct 2026:

  GET /api/v1/schedule?sportId=1&startDate=&endDate=&gameType=R,F,D,L,W&hydrate=probablePitcher,team
        dates[].games[]: gamePk, gameType (R regular; F/D/L/W postseason
        rounds), season, gameDate (UTC), officialDate, status
        .abstractGameState (Preview/Live/Final), teams.{home,away}
        .{score, team{id, name, abbreviation}, probablePitcher{id, fullName}},
        doubleHeader, seriesDescription
  GET /api/v1/game/{gamePk}/boxscore
        teams.{home,away}.players["ID<id>"]: person{id, fullName},
        position.abbreviation, battingOrder, stats.batting{hits, homeRuns,
        rbi, runs, totalBases, strikeOuts, baseOnBalls, stolenBases,
        plateAppearances}, stats.pitching{strikeOuts, outs, earnedRuns,
        hits, baseOnBalls, battersFaced, gamesStarted}
"""
import time

import requests

BASE = "https://statsapi.mlb.com"
GAME_TYPES = {"R": "regular", "F": "postseason", "D": "postseason", "L": "postseason", "W": "postseason"}

COLORS = {
    "ARI": "#A71930", "ATL": "#CE1141", "BAL": "#DF4601", "BOS": "#BD3039", "CHC": "#0E3386",
    "CWS": "#27251F", "CIN": "#C6011F", "CLE": "#00385D", "COL": "#33006F", "DET": "#0C2340",
    "HOU": "#EB6E1F", "KC": "#004687", "LAA": "#BA0021", "LAD": "#005A9C", "MIA": "#00A3E0",
    "MIL": "#12284B", "MIN": "#002B5C", "NYM": "#FF5910", "NYY": "#0C2340", "ATH": "#003831",
    "OAK": "#003831", "PHI": "#E81828", "PIT": "#FDB827", "SD": "#2F241D", "SF": "#FD5A1E",
    "SEA": "#0C2C56", "STL": "#C41E3A", "TB": "#092C5C", "TEX": "#003278", "TOR": "#134A8E",
    "WSH": "#AB0003",
}

BAT_KEYS = ("hits", "homeRuns", "rbi", "runs", "totalBases", "strikeOuts", "baseOnBalls", "stolenBases",
            "doubles", "triples", "plateAppearances", "hitByPitch", "atBats")
PITCH_KEYS = ("strikeOuts", "outs", "earnedRuns", "hits", "baseOnBalls", "battersFaced", "homeRuns",
              "pitchesThrown", "strikes", "balls", "wins")
# Bumped when a stat line gains keys; the seeder's --full run re-reads box
# scores whose stored lines are older (database/mlb_seeder.py).
STATS_VERSION = 2


class MLBClient:
    def __init__(self, session=None, pause: float = 0.1):
        self.s = session or requests.Session()
        self.pause = pause

    def get(self, path: str, **params):
        for attempt in range(3):
            r = self.s.get(BASE + path, params=params, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            time.sleep(self.pause)
            return r.json()
        r.raise_for_status()


def player_line(entry: dict):
    """(stats dict, usage, starter) from one boxscore player entry, or None
    if he didn't bat or pitch. Batting keys as-is; pitching keys p_*."""
    st = entry.get("stats") or {}
    bat, pit = st.get("batting") or {}, st.get("pitching") or {}
    out, usage, starter = {}, 0.0, None
    if (bat.get("plateAppearances") or 0) > 0:
        out.update({k: bat.get(k, 0) or 0 for k in BAT_KEYS})
        usage += bat.get("plateAppearances") or 0
    if (pit.get("battersFaced") or 0) > 0:
        out.update({f"p_{k}": pit.get(k, 0) or 0 for k in PITCH_KEYS})
        usage += pit.get("battersFaced") or 0
        starter = bool(pit.get("gamesStarted"))
        # Quality start: a start of 6+ innings with 3 or fewer earned runs.
        out["p_qualityStart"] = int(starter and (pit.get("outs") or 0) >= 18 and (pit.get("earnedRuns") or 0) <= 3)
    if out:
        out["_v"] = STATS_VERSION
    return (out, usage, starter) if out else None
