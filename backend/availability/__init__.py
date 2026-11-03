"""
Player availability (item 27a/27d): who is out, who is uncertain, and every
version of that report, kept.

    models.py   player_availability - append-only: a row per status CHANGE
    espn.py     fetch + parse ESPN's public injury feed (NBA, WNBA, NHL, MLB, NFL)
    store.py    ingest: match players, append changes, mark players who left
                the report as cleared, drop cached picks when anything changed
    status.py   the current status per player, and what it means for a pick
    refresh.py  CLI: python -m availability.refresh [--league nba]
    poller.py   the in-app loop that keeps it current on game days

SOURCE AND RISK
ESPN's site API is public but undocumented and unlicensed for commercial
use - the same category as the roster feed already in use
(database/nba_rosters.py). Accepted for now (launch plan, data sources);
swap the fetch in espn.py for a licensed feed later, nothing else changes.
NFL also keeps the nflverse weekly report (football/models.NFLInjury); the
two are merged where a status is needed (status.merge_label).
"""
