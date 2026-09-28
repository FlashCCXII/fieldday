"""
CollegeFootballData (CFBD) source: HTTP client plus pure parsers.

Endpoints and shapes (REST v2, camelCase), confirmed against the API docs
(api.collegefootballdata.com/api/games and /api/betting, Sept 2026):

  GET /games?year=&seasonType=both   id, season, week, seasonType, startDate,
                                     completed, neutralSite, conferenceGame,
                                     homeId, homeTeam, homeConference,
                                     homeClassification, homePoints, away...
  GET /lines?year=&seasonType=both   id (= game id), homeTeam, awayTeam,
                                     homeScore, awayScore, lines: [{provider,
                                     spread, formattedSpread, spreadOpen,
                                     overUnder, overUnderOpen, ...}]
  GET /teams/fbs?year=               id, school, mascot, abbreviation,
                                     conference, classification, color,
                                     alternateColor, logos[]

Auth: `Authorization: Bearer <CFBD_KEY>`. Free tier is 1,000 calls/month;
a season costs 3 calls, the daily refresh 2.

THE SPREAD SIGN
---------------
The NFL work already shipped one sign inversion (nflverse's spread_line read
backwards for months). So CFBD's `spread` is not trusted by assumption. The
home margin is taken from `formattedSpread` ("Alabama -7"), which NAMES the
favoured side; `spread` is only a fallback. And cfb_seeder checks every
season it loads: the implied home margins must correlate positively with the
actual results, or the seed fails loudly instead of storing inverted lines.
"""

import os
import re
from datetime import datetime
from typing import Dict, Iterable, List, Optional

from core import clock

BASE_URL = "https://api.collegefootballdata.com"

# Which book's line to store when several are posted. Consensus first; then
# the large US books; anything else after. CFBD's `spread` is the closing
# number (the opener is `spreadOpen`), which is what the backtest compares to.
PROVIDER_PREFERENCE = ("consensus", "DraftKings", "ESPN Bet", "Bovada",
                       "William Hill (New Jersey)", "teamrankings", "numberfire")


def clean_key(raw: str) -> str:
    """
    The key as pasted into a secret, made safe for an HTTP header. Secrets
    pasted from a browser often carry a trailing newline or space - which
    `requests` rightly refuses in a header value (the first production run
    failed on exactly that) - or a "Bearer " prefix copied along with the key.
    """
    key = (raw or "").strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    return key


class CFBDClient:
    def __init__(self, key: Optional[str] = None, session=None):
        raw = key or os.getenv("CFBD_KEY") or os.getenv("CFBD_API_KEY") or ""
        self.key = clean_key(raw)
        if not self.key:
            raise RuntimeError(
                "CFBD_KEY is not set. Get a free key at collegefootballdata.com/key "
                "and add it as an environment variable (a GitHub secret for the workflow).")
        if session is None:
            import requests
            session = requests.Session()
        self.session = session
        self.calls = 0

    def get(self, path: str, **params):
        self.calls += 1
        resp = self.session.get(
            f"{BASE_URL}{path}", params={k: v for k, v in params.items() if v is not None},
            headers={"Authorization": f"Bearer {self.key}", "Accept": "application/json"},
            timeout=60,
        )
        if resp.status_code == 401:
            raise RuntimeError("CFBD rejected the key (401). Check the CFBD_KEY secret.")
        if resp.status_code == 429:
            raise RuntimeError("CFBD rate limit / monthly quota reached (429).")
        resp.raise_for_status()
        return resp.json()


# --- Parsers (pure; tested offline in tests/test_cfb_source.py) --------------

def _parse_dt(value) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def involves_fbs(game: dict) -> bool:
    return "fbs" in (game.get("homeClassification"), game.get("awayClassification"))


def teams_from_games(games: Iterable[dict]) -> Dict[str, dict]:
    """Every team that appears in these games, keyed by CFBD id (as a string)."""
    out: Dict[str, dict] = {}
    for g in games:
        for side in ("home", "away"):
            tid = g.get(f"{side}Id")
            if tid is None:
                continue
            out[str(tid)] = {
                "ext_id": str(tid),
                "name": g.get(f"{side}Team"),
                "conference": g.get(f"{side}Conference"),
                "classification": g.get(f"{side}Classification"),
            }
    return out


def parse_fbs_teams(rows: Iterable[dict]) -> Dict[str, dict]:
    """Branding and abbreviations for FBS teams, keyed by CFBD id."""
    out = {}
    for t in rows:
        logos = t.get("logos") or []
        out[str(t["id"])] = {
            "ext_id": str(t["id"]),
            "name": t.get("school"),
            "abbr": t.get("abbreviation"),
            "mascot": t.get("mascot"),
            "conference": t.get("conference"),
            "classification": t.get("classification") or "fbs",
            "color": t.get("color"),
            "alt_color": t.get("alternateColor"),
            "logo_url": logos[0] if logos else None,
        }
    return out


def parse_game(g: dict) -> dict:
    start = _parse_dt(g.get("startDate"))
    # startDate is UTC. The game's DATE is its US Eastern date - a 7:30pm ET
    # Saturday kickoff is 23:30 UTC, but 8pm ET is already Sunday in UTC, and
    # reading the UTC date filed every Saturday night game under Sunday.
    game_date = clock.et_date(start)
    if g.get("startTimeTBD"):
        # Kickoff not set yet; CFBD parks these at a placeholder hour, which
        # would show as a real (wrong) time. Keep the date, drop the time.
        start = None
    return {
        "ext_id": str(g["id"]),
        "season": g.get("season"),
        "week": g.get("week"),
        "season_type": g.get("seasonType"),
        "start_time": start,
        "game_date": game_date,
        "neutral_site": bool(g.get("neutralSite")),
        "conference_game": bool(g.get("conferenceGame")),
        "home_ext": str(g["homeId"]),
        "away_ext": str(g["awayId"]),
        "home_score": g.get("homePoints"),
        "away_score": g.get("awayPoints"),
        "completed": bool(g.get("completed")),
    }


_FORMATTED = re.compile(r"^\s*(?P<team>.+?)\s+(?P<num>[+-]?\d+(?:\.\d+)?)\s*$")


def home_margin_from_line(line: dict, home_team: str, away_team: str) -> Optional[float]:
    """
    The HOME side's expected margin (positive = home favoured) from one CFBD
    line, or None if it can't be determined.

    formattedSpread names a team with a number, book-style: "Alabama -7"
    means Alabama is favoured by 7. If Alabama is home, home margin = +7; if
    away, -7. A "+" number on a named team means that team is the underdog.
    """
    fmt = (line.get("formattedSpread") or "").strip()
    if fmt:
        if fmt.lower() in ("pk", "pick", "pick'em", "even"):
            return 0.0
        m = _FORMATTED.match(fmt)
        if m:
            team, num = m.group("team").strip(), float(m.group("num"))
            if team == home_team:
                return -num
            if team == away_team:
                return num
    # Fallback: `spread` as the home side's book number (negative = home
    # favoured), the common convention. The seeder's correlation check is what
    # catches it if that assumption is ever wrong.
    spread = line.get("spread")
    return -float(spread) if spread is not None else None


def pick_line(lines: List[dict], home_team: str, away_team: str) -> Optional[dict]:
    """The preferred provider's line: {home_margin, total, provider}."""
    def rank(line):
        prov = line.get("provider") or ""
        return PROVIDER_PREFERENCE.index(prov) if prov in PROVIDER_PREFERENCE else len(PROVIDER_PREFERENCE)

    best = None
    for line in sorted(lines or [], key=rank):
        margin = home_margin_from_line(line, home_team, away_team)
        total = line.get("overUnder")
        if margin is None and total is None:
            continue
        best = {"home_margin": margin, "total": float(total) if total else None,
                "provider": line.get("provider")}
        if margin is not None and total:
            break                      # complete line from the best provider
    return best


def sign_check(pairs: List[tuple]) -> Optional[float]:
    """
    Correlation between implied home margins and actual home margins over
    completed games. Positive and sizeable (~0.6 for real closing lines) when
    the sign is right; negative if the lines were read backwards. None when
    there are too few games to say.
    """
    pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
    if len(pairs) < 30:
        return None
    n = len(pairs)
    mx = sum(a for a, _ in pairs) / n
    my = sum(b for _, b in pairs) / n
    sxy = sum((a - mx) * (b - my) for a, b in pairs)
    sxx = sum((a - mx) ** 2 for a, _ in pairs)
    syy = sum((b - my) ** 2 for _, b in pairs)
    if sxx == 0 or syy == 0:
        return None
    return sxy / (sxx * syy) ** 0.5
