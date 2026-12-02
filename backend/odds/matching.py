"""
Match The Odds API's events and player names to our games and players.

Names are the only join key the API offers, so matching is deliberately
strict: an exact match after normalising, within the two teams in the game.
A name that matches nobody - or more than one player - is SKIPPED and
counted, never guessed. A wrong player's line on a card is worse than none.
"""
import re
import unicodedata
from datetime import timedelta

SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}

# Short forms books use that differ from the roster's. Both sides go through
# norm(), so only real differences belong here.
ALIASES = {
    "gabe davis": "gabriel davis",
    "josh palmer": "joshua palmer",
    "hollywood brown": "marquise brown",
    "chig okonkwo": "chigoziem okonkwo",
}


def norm(name) -> str:
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    s = re.sub(r"[.'`’]", "", s.lower())
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    parts = [p for p in s.split() if p not in SUFFIXES]
    out = " ".join(parts)
    return ALIASES.get(out, out)


def index_players(players):
    """[(id, name)] -> {normalised name: id}, dropping names shared by two players."""
    seen, dup = {}, set()
    for pid, name in players:
        k = norm(name)
        if not k:
            continue
        if k in seen and seen[k] != pid:
            dup.add(k)
        seen[k] = pid
    for k in dup:
        seen.pop(k, None)
    return seen


def resolve(idx, name):
    """
    The player id for a posted name, or None. Exact (normalised) first; then
    a SHORT FIRST NAME: same last name, and one first name starts the other
    ("Ron Holland" ~ "Ronald Holland II", "Josh" ~ "Joshua", "Cam" ~
    "Cameron") - accepted only when exactly one player in the game fits, and
    the shorter first name has 3+ letters. Anything else is skipped, not guessed.
    """
    k = norm(name)
    if not k:
        return None
    if k in idx:
        return idx[k]
    parts = k.split()
    if len(parts) < 2:
        return None
    first, last = parts[0], parts[1:]
    hits = set()
    for key, pid in idx.items():
        kp = key.split()
        if len(kp) < 2 or kp[1:] != last:
            continue
        a, b = sorted((first, kp[0]), key=len)
        if len(a) >= 3 and b.startswith(a):
            hits.add(pid)
    return hits.pop() if len(hits) == 1 else None


# Words club names carry or drop between sources ("Arsenal FC" / "Arsenal").
CLUB_WORDS = {"fc", "cf", "afc", "sc", "ac", "club", "de", "the", "calcio", "sv", "vfb", "vfl", "tsg", "rc", "ssc"}

# Our soccer clubs carry ESPN's short names; the books post full ones. Each
# pair was seen unmatched in the Odds refresh log (Dec 2026) - stated, not
# guessed. Keys are normalised (norm()).
TEAM_ALIASES = {
    "barca": "barcelona",
    "hsv": "hamburger sv",
    "mgladbach": "borussia monchengladbach",
    "psg": "paris saint germain",
    "stade rennais": "rennes",
    "shaktar": "shakhtar donetsk",
    "pae aek": "aek athens",
    "sporting cp": "sporting lisbon",
}


def _tokens(name):
    n = norm(name)
    return [t for t in TEAM_ALIASES.get(n, n).split() if t not in CLUB_WORDS]


def team_names_match(ours, theirs) -> bool:
    """
    Exact after normalising (and TEAM_ALIASES), or every word of the shorter
    name starts a word of the longer one, in order - "Man City" ~ "Manchester
    City", "Bayern" ~ "Bayern Munich". An initialism matches only through
    TEAM_ALIASES ("PSG"), never by guessing ("OM" !~ "Olympique Marseille").
    """
    a, b = _tokens(ours), _tokens(theirs)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    i = 0
    for tok in short:
        while i < len(long_) and not long_[i].startswith(tok):
            i += 1
        if i == len(long_):
            return False
        i += 1
    return True


def match_event(event, games, team_name_of, et_date, loose=False):
    """
    The game (from `games`) this event is: same home and away team names and
    an Eastern date within a day of the event's kickoff. None if not exactly one.

    `loose` (team-level lines only, never player names): names may differ by
    club words and abbreviations (team_names_match). Still both sides, still
    the date, still exactly one game - a team plays once a day.
    """
    home, away = norm(event.get("home_team")), norm(event.get("away_team"))
    day = et_date(event.get("commence_time"))
    on_day = [g for g in games if day is None or g.game_date is None or abs((g.game_date - day).days) <= 1]
    hits = [g for g in on_day if norm(team_name_of(g, "home")) == home and norm(team_name_of(g, "away")) == away]
    if not hits and loose:
        hits = [g for g in on_day if team_names_match(team_name_of(g, "home"), event.get("home_team"))
                and team_names_match(team_name_of(g, "away"), event.get("away_team"))]
    return hits[0] if len(hits) == 1 else None


def within(td_hours):
    return timedelta(hours=td_hours)
