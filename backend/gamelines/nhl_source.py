"""
NHL data from the league's own public web API (api-web.nhle.com) - the
endpoints behind nhl.com; no key. Undocumented officially; community
reference: github.com/Zmalski/NHL-API-Reference. Shapes checked against
live responses on 7 Oct 2026:

  GET /v1/schedule/{YYYY-MM-DD}     gameWeek[] (7 days) -> games[]:
        id, season (20262027), gameType (1 pre, 2 regular, 3 playoff),
        startTimeUTC, gameState (FUT/PRE/LIVE/CRIT/FINAL/OFF), neutralSite,
        awayTeam/homeTeam {id, abbrev, placeName.default, commonName.default,
        logo, score (once played)}; nextStartDate
  GET /v1/gamecenter/{id}/boxscore   gameOutcome.lastPeriodType (REG/OT/SO),
        homeTeam/awayTeam {score, sog}, playerByGameStats.{homeTeam,awayTeam}
        .{forwards,defense,goalies}[]: playerId, name.default ("S. Bennett"),
        position, goals, assists, points, sog, hits, blockedShots,
        powerPlayGoals, pim, toi ("19:15"); goalies: saves, shotsAgainst,
        goalsAgainst, starter, toi
  GET /v1/roster/{abbrev}/current    forwards/defensemen/goalies[]: id,
        firstName.default, lastName.default, positionCode, headshot
"""
import time
from typing import Optional

import requests

BASE = "https://api-web.nhle.com"
FINAL_STATES = {"FINAL", "OFF"}

# Primary colours, for the team badge (the API carries logos, not colours).
COLORS = {
    "ANA": "#F47A38", "BOS": "#FFB81C", "BUF": "#003087", "CGY": "#C8102E", "CAR": "#CE1126",
    "CHI": "#CF0A2C", "COL": "#6F263D", "CBJ": "#002654", "DAL": "#006847", "DET": "#CE1126",
    "EDM": "#041E42", "FLA": "#C8102E", "LAK": "#111111", "MIN": "#154734", "MTL": "#AF1E2D",
    "NSH": "#FFB81C", "NJD": "#CE1126", "NYI": "#00539B", "NYR": "#0038A8", "OTT": "#C52032",
    "PHI": "#F74902", "PIT": "#FCB514", "SJS": "#006D75", "SEA": "#001628", "STL": "#002F87",
    "TBL": "#002868", "TOR": "#00205B", "UTA": "#71AFE5", "VAN": "#00205B", "VGK": "#B4975A",
    "WSH": "#C8102E", "WPG": "#041E42",
}


class NHLClient:
    def __init__(self, session=None, pause: float = 0.15):
        self.s = session or requests.Session()
        self.pause = pause

    def get(self, path: str):
        for attempt in range(3):
            r = self.s.get(BASE + path, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            time.sleep(self.pause)
            return r.json()
        r.raise_for_status()


def toi_minutes(toi: Optional[str]) -> float:
    if not toi or ":" not in str(toi):
        return 0.0
    m, s = str(toi).split(":")[:2]
    return int(m) + int(s) / 60


def season_start_year(season_code) -> int:
    """20262027 -> 2026."""
    return int(str(season_code)[:4])


def team_info(t: dict) -> dict:
    place = (t.get("placeName") or {}).get("default") or ""
    common = (t.get("commonName") or {}).get("default") or ""
    abbr = t.get("abbrev")
    return {"name": f"{place} {common}".strip() or abbr, "abbr": abbr, "mascot": common or None,
            "color": COLORS.get(abbr), "logo_url": t.get("logo")}


STATS_VERSION = 2     # see database/nhl_seeder.py: --full re-reads older lines


def skater_stats(p: dict, extra: dict = None) -> dict:
    keys = ("goals", "assists", "points", "sog", "hits", "blockedShots", "powerPlayGoals", "pim", "plusMinus")
    out = {k: p.get(k, 0) or 0 for k in keys}
    out["toiMin"] = round(toi_minutes(p.get("toi")), 2)
    # Faceoffs won and power-play points aren't in the box score - they come
    # from the play-by-play (pbp_counts), keyed by player.
    extra = extra or {}
    out["faceoffsWon"] = extra.get("faceoffsWon", 0)
    out["powerPlayPoints"] = extra.get("powerPlayPoints", 0)
    out["_v"] = STATS_VERSION
    return out


def pbp_counts(pbp: dict) -> dict:
    """
    {playerId: {"faceoffsWon": n, "powerPlayPoints": n}} from
    /v1/gamecenter/{id}/play-by-play (shape checked 13 Oct 2026):
      faceoff  details.winningPlayerId
      goal     details.scoringPlayerId / assist1PlayerId / assist2PlayerId,
               eventOwnerTeamId, situationCode "AGAS HSHG" digits:
               away goalie (1/0), away skaters, home skaters, home goalie.
    A power-play point is a goal or assist with the scoring side having more
    skaters on the ice while its own goalie is in net (an empty-net extra
    attacker isn't a power play).
    """
    home_id = (pbp.get("homeTeam") or {}).get("id")
    out = {}

    def bump(pid, key):
        if pid:
            out.setdefault(pid, {"faceoffsWon": 0, "powerPlayPoints": 0})[key] += 1
    for play in pbp.get("plays") or []:
        kind, d = play.get("typeDescKey"), play.get("details") or {}
        if kind == "faceoff":
            bump(d.get("winningPlayerId"), "faceoffsWon")
        elif kind == "goal":
            code = str(play.get("situationCode") or "")
            if len(code) != 4 or not code.isdigit():
                continue
            away_g, away_s, home_s, home_g = (int(c) for c in code)
            home_scored = d.get("eventOwnerTeamId") == home_id
            own_g, own_s, opp_s = (home_g, home_s, away_s) if home_scored else (away_g, away_s, home_s)
            if own_g == 1 and own_s > opp_s:
                for k in ("scoringPlayerId", "assist1PlayerId", "assist2PlayerId"):
                    bump(d.get(k), "powerPlayPoints")
    return out


def goalie_stats(p: dict) -> dict:
    return {"saves": p.get("saves", 0) or 0, "shotsAgainst": p.get("shotsAgainst", 0) or 0,
            "goalsAgainst": p.get("goalsAgainst", 0) or 0}
