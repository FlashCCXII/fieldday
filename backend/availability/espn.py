"""
ESPN's public injury feed, one request per league:

    https://site.api.espn.com/apis/site/v2/sports/<sport>/<league>/injuries

Shape (verified Nov 2026 for NBA, NHL, WNBA, MLB, NFL; MLB uses "60-Day-IL",
NFL lists "Active" for players cleared to play):
    {"injuries": [{"id": "<team id>", "displayName": "Atlanta Hawks",
                   "injuries": [{"id", "status": "Day-To-Day", "date": "...Z",
                                 "shortComment", "longComment",
                                 "type": {"name": "INJURY_STATUS_DAYTODAY", ...},
                                 "details": {"type": "Ankle", "returnDate": "2026-11-02",
                                             "fantasyStatus": {"abbreviation": "GTD"}},
                                 "athlete": {"displayName", "links": [{"href": ".../id/4701230/..."}],
                                             "headshot": {"href": ".../full/4701230.png"}}}]}]}

parse() is pure (tested on fixtures); fetch() is the only network call.
"""
import re
from datetime import date, datetime
from typing import List, Optional

PATHS = {"nba": "basketball/nba", "wnba": "basketball/wnba", "nhl": "hockey/nhl",
         "mlb": "baseball/mlb", "nfl": "football/nfl"}
BASE = "https://site.api.espn.com/apis/site/v2/sports"

OUT, DOUBTFUL, QUESTIONABLE, DAY_TO_DAY, PROBABLE, AVAILABLE = (
    "OUT", "DOUBTFUL", "QUESTIONABLE", "DAY_TO_DAY", "PROBABLE", "AVAILABLE")

_BY_TYPE = {"OUT": OUT, "DAYTODAY": DAY_TO_DAY, "DAY_TO_DAY": DAY_TO_DAY, "QUESTIONABLE": QUESTIONABLE,
            "DOUBTFUL": DOUBTFUL, "PROBABLE": PROBABLE, "ACTIVE": AVAILABLE}
# Anything meaning "not playing for a while" is OUT for our purposes.
_OUT_WORDS = ("IR", "INJURED_RESERVE", "RESERVE", "SUSPENSION", "SUSPENDED", "PUP", "NFI", "IL")


def normalize(type_name: Optional[str], label: Optional[str]) -> Optional[str]:
    """ESPN's status -> one of ours, or None if it says nothing usable."""
    t = (type_name or "").upper().replace("INJURY_STATUS_", "")
    if t in _BY_TYPE:
        return _BY_TYPE[t]
    if t and (t.endswith("DAYIL") or any(t == w or t.startswith(w + "_") or t.endswith("_" + w) or w in t.split("_")
                                          for w in _OUT_WORDS)):
        return OUT                         # MLB "INJURY_STATUS_60DAYIL", NFL/NHL "IR", suspensions
    lab = (label or "").strip().lower()
    if not lab:
        return None
    if "day-to-day" in lab or "day to day" in lab:
        return DAY_TO_DAY
    for word, status in (("questionable", QUESTIONABLE), ("doubtful", DOUBTFUL), ("probable", PROBABLE)):
        if word in lab:
            return status
    if lab == "out" or "-il" in lab or " il" in lab or "injured" in lab or "reserve" in lab or "suspen" in lab:
        return OUT
    if lab in ("active", "available"):
        return AVAILABLE
    return None


def reason_of(status_label: str, detail_type: Optional[str]) -> str:
    lab, d = (status_label or "").lower(), (detail_type or "").lower()
    if "suspen" in lab or "suspen" in d:
        return "suspension"
    for word in ("rest", "illness", "personal"):
        if word in d:
            return word
    if "not injury" in d:
        return "other"
    return "injury" if d else "other"


def _athlete_id(a: dict) -> Optional[str]:
    if a.get("id"):
        return str(a["id"])
    for link in a.get("links") or []:
        m = re.search(r"/id/(\d+)", link.get("href") or "")
        if m:
            return m.group(1)
    m = re.search(r"/(\d+)\.png", (a.get("headshot") or {}).get("href") or "")
    return m.group(1) if m else None


def _date(s) -> Optional[date]:
    try:
        return date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def _when(s) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def parse(payload: dict) -> List[dict]:
    """Feed JSON -> [{source_id, player_name, team, status, label, reason, detail, comment, return_date, reported_at}]."""
    out = []
    for team in (payload or {}).get("injuries") or []:
        team_name = team.get("displayName")
        for e in team.get("injuries") or []:
            a = e.get("athlete") or {}
            sid = _athlete_id(a)
            label = e.get("status") or (e.get("type") or {}).get("description")
            status = normalize((e.get("type") or {}).get("name"), label)
            if not sid or status is None:
                continue
            det = e.get("details") or {}
            detail = " ".join(x for x in (det.get("side"), det.get("type")) if x) or None
            out.append({
                "source_id": sid, "player_name": a.get("displayName"), "team": team_name,
                "status": status, "label": label, "reason": reason_of(label, det.get("type")),
                "detail": detail, "comment": (e.get("shortComment") or "")[:500] or None,
                "return_date": _date(det.get("returnDate")), "reported_at": _when(e.get("date")),
            })
    return out


def fetch(league: str, timeout: float = 20.0) -> List[dict]:
    import requests
    path = PATHS[league]
    r = requests.get(f"{BASE}/{path}/injuries", timeout=timeout, headers={"User-Agent": "FieldDay/1.0"})
    r.raise_for_status()
    return parse(r.json())
