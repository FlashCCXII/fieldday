"""
Who is on an NFL roster NOW - shared by the seeder (which records it) and the
matchup roster endpoint (which filters on it).

nfl_players is the union of five seasons of rosters, because old games still
need their player rows (backtests, bet history). So "the Colts' players" can't
be "rows whose team_abbr is IND": that included Philip Rivers and Matt Ryan
(reported 26 Sept 2026) - both correct as of their last season, neither
playing now.

Two columns decide it, both written by database/data_seeder.py:
  roster_season  newest season the player was on a roster
  roster_status  his nflverse weekly status that season (ACT, INA, RES, CUT...)
"""

# Can't play this week. Codes not listed here (ACT, INA, DEV, anything new)
# stay visible - hiding a playable player is the worse error.
DEPARTED_STATUSES = frozenset({
    "CUT",   # released
    "RET",   # retired
    "RES",   # reserve lists: injured reserve and similar
    "PUP",   # physically unable to perform
    "NFI",   # non-football injury
    "SUS",   # suspended
    "EXE",   # exempt
    "UFA",   # free agent
    "NWT",   # not with team
})


def is_current(roster_season, roster_status, current_season) -> bool:
    """Show this player on a matchup roster?

    Rows seeded before these columns existed have roster_season None and stay
    visible, so the change is safe to deploy before the next refresh.
    """
    if roster_season is None or current_season is None:
        return True
    if int(roster_season) < int(current_season):
        return False
    return str(roster_status or "").upper() not in DEPARTED_STATUSES
