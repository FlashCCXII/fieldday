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


def match_event(event, games, team_name_of, et_date):
    """
    The game (from `games`) this event is: same home and away team names and
    an Eastern date within a day of the event's kickoff. None if not exactly one.
    """
    home, away = norm(event.get("home_team")), norm(event.get("away_team"))
    day = et_date(event.get("commence_time"))
    hits = [g for g in games
            if norm(team_name_of(g, "home")) == home and norm(team_name_of(g, "away")) == away
            and (day is None or g.game_date is None or abs((g.game_date - day).days) <= 1)]
    return hits[0] if len(hits) == 1 else None


def within(td_hours):
    return timedelta(hours=td_hours)
