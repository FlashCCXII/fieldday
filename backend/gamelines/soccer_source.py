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
    "epl": "PL", "laliga": "PD", "bundesliga": "BL1", "seriea": "SA", "ligue1": "FL1",
    "ucl": "CL", "worldcup": "WC", "euro": "EC",
}
NEUTRAL_STAGES = {"FINAL"}          # finals are at a neutral venue

# --- club colours ---------------------------------------------------------------------
# football-data's /competitions/{code}/teams gives clubColors as words
# ("Red / White", "Sky Blue / White"). Words -> hex below; white and other
# near-white first colours fall through to the second so a badge never
# disappears on the light theme. The biggest clubs get their exact brand
# colour (keyed by football-data team id, stable across competitions).
COLOR_WORDS = {
    "red": "#D71920", "dark red": "#9B1B30", "crimson": "#B5121B", "scarlet": "#E4002B",
    "claret": "#7A263A", "maroon": "#7A1F2B", "burgundy": "#7A1F2B", "garnet": "#A50044",
    "blue": "#1C4FA0", "royal blue": "#1D428A", "navy blue": "#132257", "navy": "#132257",
    "dark blue": "#0B2265", "sky blue": "#6CABDD", "light blue": "#6CABDD", "azure": "#0068A8",
    "green": "#00843D", "dark green": "#0B4A2A", "yellow": "#FDE100", "gold": "#C9A227",
    "amber": "#FDB913", "orange": "#F36C21", "black": "#111111", "purple": "#5A2D82",
    "violet": "#5A2D82", "grey": "#7A7A7A", "gray": "#7A7A7A", "silver": "#A7A9AC",
    "brown": "#6B4226", "pink": "#E8A3C2", "white": "#FFFFFF",
}
LIGHT = {"#FFFFFF", "#FDE100", "#E8A3C2", "#A7A9AC"}
# (primary, secondary) - the badge fill and its keyline (TeamBadge). A white
# primary is fine here: the keyline carries the colour on the light theme.
CLUB_COLORS = {
    "57": ("#EF0107", "#FFFFFF"),   # Arsenal
    "65": ("#6CABDD", "#1C2C5B"),   # Manchester City
    "64": ("#C8102E", "#00B2A9"),   # Liverpool
    "61": ("#034694", "#FFFFFF"),   # Chelsea
    "66": ("#DA291C", "#FBE122"),   # Manchester United
    "73": ("#FFFFFF", "#132257"),   # Tottenham
    "86": ("#FFFFFF", "#00529F"),   # Real Madrid: white, crest blue
    "81": ("#A50044", "#004D98"),   # Barcelona: blaugrana
    "78": ("#CB3524", "#272E61"),   # Atletico Madrid
    "5": ("#DC052D", "#0066B2"),    # Bayern
    "4": ("#FDE100", "#000000"),    # Dortmund
    "524": ("#004170", "#DA291C"),  # PSG
    "109": ("#000000", "#FFFFFF"),  # Juventus
    "108": ("#0068A8", "#000000"),  # Inter
    "98": ("#FB090B", "#000000"),   # Milan
    "113": ("#12A0D7", "#FFFFFF"),  # Napoli
}


def club_colors(team_id, words: str):
    """(primary, secondary) hex for a club, or (None, None)."""
    found = []
    for part in (words or "").replace(",", "/").split("/"):
        hexv = COLOR_WORDS.get(part.strip().lower())
        if hexv:
            found.append(hexv)
    override = CLUB_COLORS.get(str(team_id))
    if override:
        return override
    if not found:
        return None, None
    primary = next((c for c in found if c not in LIGHT), found[0])
    secondary = next((c for c in found if c != primary), None)
    return primary, secondary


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
