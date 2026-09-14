# backend/database/seasons.py
#
# Which season is "now".
#
# This was previously a hardcoded constant in each seeder, with a comment
# explaining why the calendar year was wrong. That works until the calendar
# moves past it: with NFL_CURRENT_SEASON pinned to 2025, a seed run in
# September 2026 loaded nothing newer than the previous February's Super Bowl,
# and the schedule screen had no upcoming fixture to show. A constant that has
# to be edited every August is a constant that will be stale every August.

from datetime import date

# nflverse's `stats_player_week_YYYY.parquet` release supersedes the older
# `player_stats` release that nfl_data_py's import_weekly_data reads. Seasons
# after this one must come from the direct parquet URLs instead.
LAST_LEGACY_WEEKLY_SEASON = 2024


def current_nfl_season(today: date | None = None) -> int:
    """
    NFL seasons are labelled by their START year and run September to February,
    so January and February belong to the season that began the previous year.

    March is the rollover: the league year starts in mid-March, and nflverse
    publishes the new season's schedule well before September.
    """
    today = today or date.today()
    return today.year if today.month >= 3 else today.year - 1


def current_nba_season(today: date | None = None) -> int:
    """
    NBA seasons are labelled by their END year - 2026 means 2025-26 - which is
    the convention hoopR's file names use.

    Rolls over in July, after the finals and the draft, so a seed run in the
    summer picks up the upcoming season's schedule as soon as it's published
    rather than sitting on the finished one.
    """
    today = today or date.today()
    return today.year + 1 if today.month >= 7 else today.year
