"""
Soccer player match stats from ESPN's public JSON endpoints (Dec 2026).

ESPN publishes no official API and its site terms don't grant commercial use.
Daniel chose to use it anyway and ask ESPN, removing it if they refuse. The
football-data.org free tier (our fixture source) has no player stats, and no
free source with current per-match player stats allows commercial use.

What's read, per finished match (all verified against live responses, 30 Nov 2026):
  site API   /apis/site/v2/sports/soccer/{slug}/scoreboard?dates=YYYYMMDD
             -> events, competitors {homeAway, team {id, abbreviation, displayName,
                shortDisplayName}}, status.type.completed
  core API   .../events/{eid}/competitions/{eid}/competitors/{tid}/roster
             -> entries {playerId, starter, athlete {$ref}, statistics {$ref}}
             .../roster/{pid}/statistics/0 -> splits.categories[].stats[] {name, value}
             .../athletes/{pid} -> displayName, position {name, abbreviation}
About 35 calls a match (one per player who played). Paced at ~5 a second.
"""
import re
import time
import unicodedata
from datetime import datetime, timedelta
from typing import Dict, List, Optional

SLUGS = {"epl": "eng.1", "laliga": "esp.1", "bundesliga": "ger.1", "seriea": "ita.1", "ligue1": "fra.1",
         "ucl": "uefa.champions"}
SITE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
CORE = "https://sports.core.api.espn.com/v2/sports/soccer/leagues"
USER_AGENT = "FieldDay/1.0 (fielddayplays.com)"
MIN_INTERVAL = 0.2

# Kept from the per-match statistics (everything a market or a later model may read).
KEEP = ("minutes", "starts", "appearances", "totalShots", "shotsOnTarget", "totalGoals", "goalAssists", "saves",
        "goalsConceded", "shotsFaced", "foulsCommitted", "foulsSuffered", "yellowCards", "redCards", "totalPasses",
        "accuratePasses", "totalTackles", "effectiveTackles", "interceptions", "offsides", "totalCrosses", "touches",
        "shotAssists", "expectedGoals", "expectedAssists", "wonCorners", "totalClearance", "blockedShots")
POSITIONS = {"goalkeeper": "G", "defender": "D", "midfielder": "M", "forward": "F"}


class ESPNClient:
    def __init__(self, session=None, min_interval: float = MIN_INTERVAL):
        import requests
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        self.min_interval, self._last, self.calls = min_interval, 0.0, 0

    def get(self, url: str, **params) -> Optional[dict]:
        url = url.replace("http://", "https://", 1)
        for attempt in range(3):
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.calls += 1
            r = self.s.get(url, params=params or None, timeout=20)
            if r.status_code == 404:
                return None
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        return None

    def scoreboard(self, league: str, day) -> dict:
        return self.get(f"{SITE}/{SLUGS[league]}/scoreboard", dates=day.strftime("%Y%m%d")) or {}

    def roster(self, league: str, event_id: str, team_id: str) -> dict:
        return self.get(f"{CORE}/{SLUGS[league]}/events/{event_id}/competitions/{event_id}/competitors/{team_id}/roster") or {}


# --- pure parsers ------------------------------------------------------------------------

def parse_events(scoreboard: dict) -> List[dict]:
    """-> [{"id", "start", "completed", "home": {...}, "away": {...}}] with team {id, abbr, names}."""
    out = []
    for e in (scoreboard or {}).get("events") or []:
        comp = ((e.get("competitions") or [{}])[0]) or {}
        sides = {}
        for c in comp.get("competitors") or []:
            t = c.get("team") or {}
            sides[c.get("homeAway")] = {"id": str(t.get("id") or c.get("id") or ""), "abbr": t.get("abbreviation"),
                                        "names": [n for n in (t.get("displayName"), t.get("shortDisplayName"),
                                                              t.get("name"), t.get("location")) if n]}
        if "home" not in sides or "away" not in sides:
            continue
        status = ((comp.get("status") or e.get("status") or {}).get("type") or {})
        start = e.get("date") or comp.get("date")
        out.append({"id": str(e.get("id")), "completed": bool(status.get("completed")),
                    "start": datetime.fromisoformat(start.replace("Z", "+00:00")) if start else None,
                    "home": sides["home"], "away": sides["away"]})
    return out


def parse_roster(roster: dict) -> List[dict]:
    out = []
    for e in (roster or {}).get("entries") or []:
        pid = e.get("playerId")
        if pid is None:
            continue
        out.append({"id": str(pid), "starter": bool(e.get("starter")),
                    "subbed_in": bool((e.get("subbedIn") or {}).get("didSub")),
                    "stats_ref": (e.get("statistics") or {}).get("$ref"),
                    "athlete_ref": (e.get("athlete") or {}).get("$ref")})
    return out


def parse_stats(payload: dict) -> Dict[str, float]:
    out = {}
    for cat in ((payload or {}).get("splits") or {}).get("categories") or []:
        for s in cat.get("stats") or []:
            if s.get("name") in KEEP and s.get("value") is not None:
                out[s["name"]] = float(s["value"])
    return out


def parse_athlete(payload: dict) -> dict:
    pos = (payload or {}).get("position") or {}
    return {"name": (payload or {}).get("displayName") or (payload or {}).get("fullName"),
            "position": POSITIONS.get((pos.get("name") or "").lower()) or (pos.get("abbreviation") or None)}


# --- matching ESPN events to our (football-data.org) fixtures ------------------------------

_DROP = {"fc", "cf", "afc", "sc", "ac", "ss", "as", "sv", "vfb", "vfl", "tsg", "fsv", "rc", "cd", "ud", "sd", "ca",
         "rcd", "club", "de", "the", "1", "real", "calcio", "1899", "04", "05", "09"}
_ALIAS = {"man": "manchester", "utd": "united", "spurs": "tottenham", "wolves": "wolverhampton",
          "inter": "internazionale", "psg": "paris", "bayern": "munchen", "munich": "munchen"}


def _tokens(name: str) -> set:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    toks = [_ALIAS.get(t, t) for t in re.split(r"[^a-z0-9]+", s) if t]
    return {t for t in toks if t not in _DROP and len(t) >= 3}


def team_score(ours, espn: dict) -> int:
    """How surely an ESPN team is our team: 3 = same abbreviation, 2 = same name, 1 = a shared word, 0 = no."""
    if ours.abbr and espn.get("abbr") and ours.abbr.upper() == espn["abbr"].upper():
        return 3
    mine = _tokens(ours.name)
    best = 0
    for n in espn.get("names") or []:
        theirs = _tokens(n)
        if mine and theirs and mine == theirs:
            best = max(best, 2)
        elif mine & theirs:
            best = max(best, 1)
    return best


def match_event(game, home_team, away_team, events: List[dict]) -> Optional[dict]:
    """Our fixture's ESPN event: both sides must match, kickoff within 12 hours. Best total score wins."""
    from datetime import timezone
    utc = lambda d: d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)  # noqa: E731
    best, best_score = None, 0
    kick = utc(game.start_time)
    for e in events:
        if kick and e["start"] and abs((utc(e["start"]) - kick).total_seconds()) > 12 * 3600:
            continue
        h, a = team_score(home_team, e["home"]), team_score(away_team, e["away"])
        if h and a and h + a > best_score:
            best, best_score = e, h + a
    return best


def days_to_check(game) -> list:
    """The UTC date of kickoff, and the ET date if it differs (ESPN files by either)."""
    days = {game.game_date}
    if game.start_time is not None:
        days.add(game.start_time.date())
    return sorted(days)
