"""
ESPN's public site API (no key) - used for the WNBA. Shapes checked against
live responses on 9 Oct 2026 (WNBA semifinals):

  GET /apis/site/v2/sports/basketball/wnba/scoreboard?dates=2026&limit=1000
      the whole season in one call: events[]: id, date (UTC), season
      {year, type: 1 pre / 2 regular / 3 post}, status.type {name
      (STATUS_SCHEDULED / STATUS_FINAL / STATUS_POSTPONED / STATUS_CANCELED),
      completed}, competitions[0] {neutralSite, notes[].headline ("WNBA
      Semifinals - Game 3"), series {summary}, competitors[] {homeAway,
      score, team {id, abbreviation, displayName, color, alternateColor,
      logo}}}
  GET /apis/site/v2/sports/basketball/wnba/summary?event={id}
      boxscore.players[] (one per team): team {id}, statistics[0] {keys[]
      ("minutes", "points", "fieldGoalsMade-fieldGoalsAttempted", ...,
      "rebounds", "assists", "turnovers", "steals", "blocks", ...),
      athletes[] {athlete {id, displayName, position.abbreviation,
      headshot.href}, starter, didNotPlay, stats[] (strings, in keys order;
      empty for a DNP)}}
  GET /apis/site/v2/sports/basketball/wnba/teams            sports[0].leagues[0].teams[].team
  GET /apis/site/v2/sports/basketball/wnba/teams/{id}/roster athletes[] {id, displayName,
      position.abbreviation, headshot.href}
"""
import time

import requests

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba"
SEASON_TYPES = {1: "preseason", 2: "regular", 3: "postseason"}
VOID = {"STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_CANCELLED", "STATUS_SUSPENDED", "STATUS_FORFEIT"}


class ESPNClient:
    def __init__(self, base: str = BASE, session=None, pause: float = 0.2):
        self.base, self.s, self.pause = base, session or requests.Session(), pause

    def get(self, path: str, **params):
        for attempt in range(3):
            r = self.s.get(self.base + path, params=params, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            time.sleep(self.pause)
            return r.json()
        r.raise_for_status()


def color(hex6):
    return f"#{hex6}" if hex6 and len(hex6) == 6 else None


def minutes(v) -> float:
    try:
        return float(str(v).split(":")[0])
    except (TypeError, ValueError):
        return 0.0


def player_line(keys, stats):
    """ESPN's string stats -> our stat dict. 'made-attempted' pairs split."""
    out = {}
    for k, v in zip(keys, stats):
        if "-" in k and isinstance(v, str) and "-" in v:
            made_k, att_k = k.split("-")
            m, a = v.split("-", 1)
            out[made_k] = float(m or 0)
            out[att_k] = float(a or 0)
        elif k == "minutes":
            out["minutes"] = minutes(v)
        else:
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                continue
    if "threePointFieldGoalsMade" in out:
        out["threes"] = out["threePointFieldGoalsMade"]
    return out
