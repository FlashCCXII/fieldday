"""
Team colours, logos and player headshots: what the API is allowed to hand out.

THE POLICY (decided Sept 2026; see docs/DESIGN-SYSTEM.md, "Imagery")

  Team COLOURS        always sent. The app draws its own team badges from the
                      abbreviation and colours - original artwork, used to
                      identify the team, not a copy of its logo.

  Team LOGOS          sent only when SHOW_TEAM_LOGOS=true.
  Player HEADSHOTS    sent only when SHOW_PLAYER_HEADSHOTS=true.

Why logos and headshots are off by default:

  * Logos are team/league trademarks. In the betting category the NFL grants
    its marks only to official partners.
  * Headshots raise two separate rights. The photos themselves belong to
    whoever took them: nflverse's `headshot_url` points at NFL.com (or ESPN)
    photos, and ESPN's terms forbid reuse. Separately, player likeness is
    licensed as a group by the players' unions - the NFLPA for any use of 6+
    players, the NBPA for 3+.

Names and statistics are a different matter and are used freely (C.B.C. v.
MLB Advanced Media, 8th Cir. 2007).

This is not legal advice. The switches exist so a decision can be made with
real advice and flipped without a code change. Because the gate is HERE,
server-side, a URL never reaches the browser while its switch is off: the
frontend has no flag of its own and simply renders an image when given one,
and the original artwork when not.
"""

import os
import re
from typing import Optional

_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def logos_enabled() -> bool:
    """Read on every call, so flipping the env var needs no code change."""
    return _flag("SHOW_TEAM_LOGOS")


def headshots_enabled() -> bool:
    return _flag("SHOW_PLAYER_HEADSHOTS")


def normalize_color(value) -> Optional[str]:
    """
    '#rrggbb', or None.

    The sources disagree on format: nflverse gives '#E31837', hoopR gives
    'e31837'. Anything that isn't six hex digits is dropped rather than passed
    through - a malformed colour would render as black and look deliberate.
    """
    if not isinstance(value, str):
        return None
    m = _HEX.match(value.strip())
    return f"#{m.group(1).upper()}" if m else None


def team_brand(abbr: Optional[str], color=None, color2=None, logo_url=None) -> dict:
    """The one shape every endpoint uses to describe how to draw a team."""
    return {
        "abbr": abbr,
        "color": normalize_color(color),
        "color2": normalize_color(color2),
        "logo_url": logo_url if (logo_url and logos_enabled()) else None,
    }


def nfl_team_brand(team) -> dict:
    """From an NFLTeam row (or None)."""
    if team is None:
        return team_brand(None)
    logo = getattr(team, "team_logo_espn", None) or getattr(team, "team_logo_wikipedia", None)
    return team_brand(team.team_abbr, getattr(team, "team_color", None),
                      getattr(team, "team_color2", None), logo)


def nba_team_brand(team) -> dict:
    """From a basketball Team row (or None)."""
    if team is None:
        return team_brand(None)
    return team_brand(team.abbreviation, getattr(team, "color", None),
                      getattr(team, "alternate_color", None), getattr(team, "logo_url", None))


# NBA player ids ARE ESPN athlete ids (the data comes from hoopR, which reads
# ESPN), so the headshot URL follows from the id and needs no column.
NBA_HEADSHOT = "https://a.espncdn.com/i/headshots/nba/players/full/{id}.png"


def nfl_headshot(player) -> Optional[str]:
    if not headshots_enabled() or player is None:
        return None
    url = getattr(player, "headshot_url", None)
    return url if isinstance(url, str) and url.startswith("http") else None


def nba_headshot(player_id) -> Optional[str]:
    if not headshots_enabled() or player_id is None:
        return None
    return NBA_HEADSHOT.format(id=int(player_id))
