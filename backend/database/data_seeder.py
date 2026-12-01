# backend/database/data_seeder.py
# This is the final, definitive version of the data seeder.
# It fixes the KeyError by correctly handling inconsistent column names from the data source.

import os
import sys
import traceback
import pandas as pd
import nfl_data_py as nfl
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from datetime import datetime

# Add the parent directory ('backend') to path to allow imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.base import Base
from football.roster import DEPARTED_STATUSES  # not-playing weekly statuses
from database.upsert import upsert_dataframe
from database.schema_migrations import run_migrations
from football.models import (
    NFLGame,
    NFLInjury,
    NFLPlayer,
    NFLPlayerGameStats,
    NFLTeam,
    NFLTeamGameStats,
)

# --- Configuration ---
# load_dotenv() is essential here, not optional. db_updater.py calls it, so
# seeding via the API picked up DATABASE_URL from .env - but running this file
# directly (`python database/data_seeder.py`) left it unset and silently fell
# back to the localhost:5432 default below, writing to a completely different
# database than the app reads. The seed appeared to succeed while the app's
# data never changed.
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. Create backend/.env with a DATABASE_URL entry "
        "(see docker-compose.yml for the local connection string). Refusing to "
        "fall back to a default, which silently seeds the wrong database."
    )

# --- Database Connection ---
engine = create_engine(DATABASE_URL)
print(f"Seeding target: {DATABASE_URL.rsplit('@', 1)[-1]}")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Derived from the date, not hardcoded. A pinned constant here silently stopped
# loading new seasons the moment the calendar passed it.
from database.seasons import LAST_LEGACY_WEEKLY_SEASON, current_nfl_season

NFL_CURRENT_SEASON = current_nfl_season()

# nflverse release layout:
# - Seasons through LAST_LEGACY_WEEKLY_SEASON come from nfl_data_py's
#   import_weekly_data, which reads the older `player_stats` release.
# - Everything after that comes from the `stats_player_week_YYYY.parquet`
#   release, fetched by URL. The two feeds have different schemas, which is
#   why process_and_load_data resolves columns by candidate name.
NFLVERSE_RELEASES = "https://github.com/nflverse/nflverse-data/releases/download"
# Full schedule for every season, including fixtures that haven't been played
# (null scores). This is where upcoming games come from.
NFL_GAMES_CSV = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"

# --- Data Normalization Mapping ---
TEAM_ABBR_MAP = {
    "ARZ": "ARI", "HST": "HOU", "CLV": "CLE", "BLT": "BAL",
    "OAK": "LV", "SD": "LAC", "STL": "LAR", "SL": "LAR", "LA": "LAR",
}

# --- Seeding Logic ---

def _write(df, table, conflict_columns, upsert):
    """
    Write a frame, either appending (full rebuild) or upserting (incremental).

    A full rebuild has just truncated, so plain appends are correct and faster.
    An incremental run is writing over rows that already exist - a stat
    correction, a game that has since been played - so it has to update in
    place rather than duplicate.
    """
    if df is None or len(df) == 0:
        return 0
    if upsert:
        return upsert_dataframe(engine, table, df, conflict_columns)
    df.to_sql(table, con=engine, if_exists='append', index=False)
    return len(df)


def ensure_schema():
    """
    Create missing tables and reconcile columns. Does NOT delete anything.

    Split out from the old create_and_clean_tables() so incremental seeding can
    get the schema right without the TRUNCATE. That truncate is the reason a
    failed seed was catastrophic rather than merely unhelpful: it lands first,
    so a crash halfway through leaves an empty database.
    """
    print("Ensuring NFL tables exist...")
    # create_all FIRST: it builds any missing table complete with every column
    # on the model. Running the ALTERs before that would try to alter tables
    # that don't exist yet and report a page of failures on a fresh database.
    # EXPLICIT table list, which is why NFLInjury has to be named here. A new
    # model is NOT picked up automatically: leave it off and the table is
    # never created, every write to it fails, and - because truncate_tables()
    # names it - the whole seed dies on UndefinedTable before fetching a
    # single row. That is the third time a change has been split across two
    # lists in this file and landed in only one.
    Base.metadata.create_all(bind=engine, tables=[
        NFLTeam.__table__, NFLPlayer.__table__, NFLGame.__table__,
        NFLPlayerGameStats.__table__, NFLTeamGameStats.__table__,
        NFLInjury.__table__,
    ])
    # Then the single source of truth for additive changes, which is what
    # reconciles a table that ALREADY existed - create_all never alters one.
    # The API runs this on boot and the backtest runs it too; the seeder did
    # not, so a column added to schema_migrations reached every path except
    # the one that writes the data.
    run_migrations(engine)
    with engine.connect() as connection:
        with connection.begin():
            # Seeder-specific DDL only. Everything else comes from
            # run_migrations() above - this list used to DUPLICATE it, which
            # meant every new column had to be added in two places, and adding
            # it in one was silent. The environment columns went into
            # schema_migrations and not here; the seed then failed on an
            # insert with `column "spread_line" does not exist`, hundreds of
            # lines after the step that was meant to create it.
            for column_ddl in (
                "ALTER TABLE nfl_player_game_stats ADD COLUMN IF NOT EXISTS team_abbr VARCHAR",
                "ALTER TABLE nfl_player_game_stats ADD COLUMN IF NOT EXISTS offense_snaps DOUBLE PRECISION",
                "CREATE INDEX IF NOT EXISTS ix_nfl_player_game_stats_team_abbr "
                "ON nfl_player_game_stats (team_abbr)",
            ):
                connection.execute(text(column_ddl))

            # Natural-key uniqueness, required for ON CONFLICT. Created here as
            # well as in schema_migrations so the seeder works against a
            # database the API has never booted against.
            for index_ddl in (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_nfl_player_game_stats "
                "ON nfl_player_game_stats (player_id, game_id)",
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_nfl_team_game_stats "
                "ON nfl_team_game_stats (team_id, game_id)",
            ):
                try:
                    connection.execute(text(index_ddl))
                except Exception as e:
                    print(f"  ⚠️  Could not create a unique index ({e}).")
                    print("     Duplicate rows from before this constraint "
                          "existed - run with --full to clear them.")
    print("NFL schema is ready.")


def truncate_tables():
    """Wipe the NFL tables. Only used by a full rebuild."""
    print("Clearing all NFL data...")
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text(
                "TRUNCATE TABLE nfl_injuries, nfl_team_game_stats, "
                "nfl_player_game_stats, nfl_games, nfl_players, nfl_teams "
                "RESTART IDENTITY CASCADE;"
            ))
    print("NFL tables are clean.")


def create_and_clean_tables():
    """Backwards-compatible wrapper: full rebuild preparation."""
    ensure_schema()
    truncate_tables()


def seasons_present():
    """Which seasons already have games loaded."""
    try:
        with engine.connect() as conn:
            return {r[0] for r in conn.execute(
                text("SELECT DISTINCT season FROM nfl_games WHERE season IS NOT NULL")
            ) if r[0] is not None}
    except Exception:
        return set()


def choose_mode(requested, expected_seasons):
    """
    Decide between a full rebuild and an incremental refresh.

    "auto" is the default and picks full whenever the database couldn't
    possibly be refreshed incrementally - it's empty, or it's missing seasons
    an incremental run would never fetch. Getting this wrong in the safe
    direction costs time; getting it wrong the other way leaves the app with a
    single season of history and no obvious symptom.
    """
    if requested in ("full", "incremental"):
        return requested

    present = seasons_present()
    if not present:
        print("Database has no NFL games - doing a full load.")
        return "full"

    missing = sorted(set(expected_seasons) - present)
    # The current season is the one an incremental run fetches, so its absence
    # is not a reason to rebuild.
    missing = [m for m in missing if m != NFL_CURRENT_SEASON]
    if missing:
        print(f"Missing seasons {missing} - doing a full load.")
        return "full"

    print(f"Seasons {sorted(present)} already loaded - refreshing "
          f"{NFL_CURRENT_SEASON} only.")
    return "incremental"

def dedupe_to_latest_season(rosters_df):
    """
    One row per player, from their MOST RECENT season.

    This was a bare `drop_duplicates(subset=['player_id'])`, which defaults to
    keep='first'. import_seasonal_rosters returns seasons in ascending order,
    so "first" meant the OLDEST season in the window - every player was filed
    under whichever team he played for up to five years ago, and never updated.

    A tester found it the obvious way: Isaiah Likely listed as a Raven, and
    J.K. Dobbins apparently missing from the site entirely (he was there, filed
    under Baltimore from 2021). Both were correct in 2021-22.
    """
    # headshot_url is kept when present. It is stored, not served - the API
    # only hands it out when SHOW_PLAYER_HEADSHOTS is on (core/branding.py).
    cols = ['season', 'player_id', 'player_name', 'position', 'team']
    if 'headshot_url' in rosters_df.columns:
        cols.append('headshot_url')
    # The season is KEPT, as roster_season: "Cleveland, 2021" and "Cleveland,
    # now" are different answers, and only the second belongs on a matchup
    # screen. A retired player keeps his last team here (his old games still
    # feed backtests and bet history) but the roster endpoint hides him because
    # his roster_season is behind the current one - see main.nfl_roster.
    return (
        rosters_df[cols]
        .sort_values('season')
        .drop_duplicates(subset=['player_id'], keep='last')
        .rename(columns={'season': 'roster_season'})
        .reset_index(drop=True)
    )


def load_teams_and_players(years_to_fetch, upsert=False):
    """Loads foundational team and player data for the specified years."""
    print("Loading NFL teams...")
    teams_df = nfl.import_team_desc()
    current_teams = ['ARI', 'ATL', 'BAL', 'BUF', 'CAR', 'CHI', 'CIN', 'CLE', 'DAL', 'DEN', 'DET', 'GB', 'HOU', 'IND', 'JAX', 'KC', 'LV', 'LAC', 'LAR', 'MIA', 'MIN', 'NE', 'NO', 'NYG', 'NYJ', 'PHI', 'PIT', 'SF', 'SEA', 'TB', 'TEN', 'WAS']
    teams_df = teams_df[teams_df['team_abbr'].isin(current_teams)]
    # Branding columns ride along when the feed has them (core/branding.py
    # decides what is ever served). Optional, so a renamed column in a future
    # nflverse release costs the colours, not the seed.
    brand_cols = [c for c in ('team_color', 'team_color2', 'team_logo_wikipedia',
                              'team_logo_espn') if c in teams_df.columns]
    teams_df = teams_df[['team_abbr', 'team_name', 'team_conf', 'team_division'] + brand_cols]
    # Sort before numbering so ids are STABLE across reseeds. They used to be
    # assigned in whatever order import_team_desc() happened to return, which
    # meant a tracked bet's nfl_team_id could point at a different franchise
    # after the next seed - silently, and with no way to notice.
    teams_df = teams_df.sort_values('team_abbr').reset_index(drop=True)
    teams_df['id'] = range(1, len(teams_df) + 1)
    _write(teams_df, 'nfl_teams', ['id'], upsert)
    print(f"Loaded {len(teams_df)} NFL teams.")

    print("Loading all players from the last 5+ seasons...")
    # The newest season is requested as soon as the calendar rolls over, which
    # can be before nflverse publishes its roster file. Rather than let one
    # missing year kill the entire seed, drop the newest and retry - the older
    # seasons are what the projections actually run on.
    rosters_df = None
    years = list(years_to_fetch)
    while years and rosters_df is None:
        try:
            rosters_df = nfl.import_seasonal_rosters(years)
        except Exception as e:
            print(f"  ⚠️  Rosters unavailable for {years[-1]} ({type(e).__name__}) - retrying without it.")
            years = years[:-1]
    if rosters_df is None:
        raise RuntimeError(f"No roster data available for any of {list(years_to_fetch)}")
    if years != list(years_to_fetch):
        print(f"  (loaded rosters for {years})")
    players_df = dedupe_to_latest_season(rosters_df)
    players_df.rename(columns={'player_id': 'id', 'player_name': 'display_name', 'team': 'team_abbr'}, inplace=True)
    players_df['team_abbr'] = players_df['team_abbr'].replace(TEAM_ABBR_MAP)

    # The seasonal file is one row per player-season, so it lags an in-season
    # move. Overlay the current season's latest weekly roster where available.
    players_df = _apply_current_rosters(players_df, max(years))

    _write(players_df, 'nfl_players', ['id'], upsert)
    print(f"Loaded {len(players_df)} players.")
    return teams_df


# Set when the weekly roster overlay succeeds. It is a more authoritative
# statement of "who is on this team now" than the last game a player appeared
# in - a player traded on Tuesday is on the new team's weekly roster but his
# most recent box score still says the old one. The game-based reconcile below
# must not overwrite it.
_WEEKLY_ROSTERS_APPLIED = False


def _apply_current_rosters(players_df, season):
    """
    Overlay the newest weekly roster onto the seasonal snapshot.

    Seasonal rosters carry one team per player per season, so a player who
    signed or was traded during the season keeps his old team until the season
    ends. Weekly rosters are published per week and reflect the move
    immediately - including for a player who has joined a team but not yet
    played a game for them, which no amount of box-score data can tell us.

    Best-effort: a missing or restructured weekly file costs currency, not the
    seed.
    """
    global _WEEKLY_ROSTERS_APPLIED
    try:
        weekly = nfl.import_weekly_rosters([season])
    except Exception as e:
        print(f"  (no weekly roster for {season}: {type(e).__name__} - "
              "using the seasonal snapshot)")
        return players_df

    if weekly is None or weekly.empty or 'week' not in weekly.columns:
        print(f"  (weekly roster for {season} unusable - using the seasonal snapshot)")
        return players_df

    weekly = weekly.copy()
    if 'status' not in weekly.columns:
        weekly['status'] = None
    # Within a week a player can appear twice (cut by one team, signed by
    # another). Sort so the row that is still ON a roster wins the tie.
    weekly['_departed'] = weekly['status'].astype(str).str.upper().isin(DEPARTED_STATUSES)
    latest = (
        weekly.sort_values(['week', '_departed'], ascending=[True, False])
        .drop_duplicates(subset=['player_id'], keep='last')[['player_id', 'team', 'status']]
        .rename(columns={'player_id': 'id', 'team': '_current_team', 'status': '_status'})
    )
    latest['_current_team'] = latest['_current_team'].replace(TEAM_ABBR_MAP)

    merged = players_df.merge(latest, on='id', how='left')
    moved = (
        merged['_current_team'].notna()
        & (merged['_current_team'] != merged['team_abbr'])
    ).sum()
    on_weekly = merged['_current_team'].notna()
    merged['team_abbr'] = merged['_current_team'].fillna(merged['team_abbr'])
    # Currency: on this season's weekly roster -> this season, with his
    # status. Everyone else keeps the season of his last seasonal roster.
    merged.loc[on_weekly, 'roster_season'] = season
    merged['roster_status'] = merged['_status'].where(on_weekly, None)
    # Whole seasons, not 2026.0 - the column is INTEGER.
    merged['roster_season'] = merged['roster_season'].map(
        lambda v: None if pd.isna(v) else int(v)).astype(object)
    _WEEKLY_ROSTERS_APPLIED = True
    gone = int(merged['roster_status'].astype(str).str.upper().isin(DEPARTED_STATUSES).sum())
    print(f"  Updated {moved:,} players to their week-{int(weekly['week'].max())} team; "
          f"{gone:,} carry a not-playing status (cut/retired/IR...).")
    return merged.drop(columns=['_current_team', '_status'])


def reconcile_player_teams():
    """
    Final pass: set each player's team from the last game he actually played.

    Fallback only. Skipped when the weekly roster overlay worked, because that
    is strictly more current: a player traded since his last game is already on
    the new team's weekly roster, and this would move him back.

    Runs after stats are loaded, since it reads
    nfl_player_game_stats.team_abbr.
    """
    if _WEEKLY_ROSTERS_APPLIED:
        print("Player teams already set from the weekly roster - "
              "skipping the box-score fallback.")
        return

    print("Reconciling player teams from most recent appearance...")
    with engine.connect() as conn:
        with conn.begin():
            before = conn.execute(text(
                "SELECT COUNT(*) FROM nfl_players p WHERE EXISTS ("
                "  SELECT 1 FROM nfl_player_game_stats s"
                "  JOIN nfl_games g ON s.game_id = g.id"
                "  WHERE s.player_id = p.id AND s.team_abbr IS NOT NULL"
                "    AND s.team_abbr <> p.team_abbr"
                "    AND g.game_date = ("
                "      SELECT MAX(g2.game_date) FROM nfl_player_game_stats s2"
                "      JOIN nfl_games g2 ON s2.game_id = g2.id"
                "      WHERE s2.player_id = p.id AND s2.team_abbr IS NOT NULL))"
            )).scalar()

            conn.execute(text(
                "UPDATE nfl_players SET team_abbr = ("
                "  SELECT s.team_abbr FROM nfl_player_game_stats s"
                "  JOIN nfl_games g ON s.game_id = g.id"
                "  WHERE s.player_id = nfl_players.id AND s.team_abbr IS NOT NULL"
                "  ORDER BY g.game_date DESC LIMIT 1)"
                " WHERE EXISTS ("
                "  SELECT 1 FROM nfl_player_game_stats s"
                "  WHERE s.player_id = nfl_players.id AND s.team_abbr IS NOT NULL)"
            ))
    print(f"  {before:,} players moved to the team of their latest appearance.")



# Positions whose props this app actually projects. Snap counts cover the whole
# roster, so filtering on snaps alone would retain five offensive linemen per
# team per game - players with snaps but no projectable stat.
# "K" is here despite kickers taking no offensive snaps: the snap-based DNP
# filter would otherwise drop every kicker row. They are kept on the strength
# of having a stat line at all.
SKILL_POSITIONS = {"QB", "RB", "FB", "WR", "TE", "K"}


def load_snap_counts(seasons):
    """
    Per player-game offensive snaps, keyed to our gsis player_id.

    Two joins are needed. snap_counts.game_id is already the nflverse game id
    string (e.g. "2024_01_ARI_BUF"), matching games_df.game_id_str - but players
    are keyed by pfr_player_id, so import_ids() provides the pfr -> gsis
    crosswalk. Returns None on any failure: the caller then falls back to the
    stat-based filter rather than dropping real games.
    """
    try:
        snaps = nfl.import_snap_counts(list(seasons))
    except Exception as e:
        print(f"  (snap counts unavailable for {list(seasons)}: {type(e).__name__}: {e})")
        return None

    if snaps is None or snaps.empty:
        return None

    try:
        ids = nfl.import_ids()
    except Exception as e:
        print(f"  (player id crosswalk unavailable: {type(e).__name__}: {e})")
        return None

    lower = {c.lower(): c for c in ids.columns}
    gsis_col = next((lower[c] for c in ("gsis_id", "gsis") if c in lower), None)
    pfr_col = next((lower[c] for c in ("pfr_id", "pfr_player_id") if c in lower), None)
    if not gsis_col or not pfr_col:
        print(f"  (crosswalk missing gsis/pfr columns; saw {sorted(ids.columns)[:12]}...)")
        return None

    crosswalk = ids[[gsis_col, pfr_col]].dropna().drop_duplicates(subset=[pfr_col])
    crosswalk.columns = ["player_id", "pfr_player_id"]

    merged = snaps.merge(crosswalk, on="pfr_player_id", how="left")
    matched = merged["player_id"].notna().sum()
    rate = matched / len(merged) * 100 if len(merged) else 0
    print(f"  snap counts: {len(merged):,} rows, {matched:,} matched to gsis id ({rate:.1f}%)")
    if rate < 50:
        print("  WARNING: low crosswalk match rate - snap filter will be unreliable.")

    merged = merged.dropna(subset=["player_id"])
    return merged[["game_id", "player_id", "offense_snaps"]].rename(
        columns={"game_id": "game_id_str"}
    )


def longest_plays_from_pbp(pbp_df, game_id_map):
    """
    Per player-game longest completion / rush / reception, from play-by-play.

    These were previously sourced from passing_air_yards / receiving_air_yards,
    which are SEASON-STYLE TOTALS for the game, not the longest single play - a
    QB's "longest pass" was showing ~250. longest_rush was never populated at
    all. The pbp frame is already downloaded for team stats, so the real values
    are a groupby away.
    """
    if pbp_df is None or pbp_df.empty:
        return None

    specs = [
        ('passer_player_id', 'passing_yards', 'longest_pass'),
        ('rusher_player_id', 'rushing_yards', 'longest_rush'),
        ('receiver_player_id', 'receiving_yards', 'longest_reception'),
    ]

    series = []
    for pid_col, yards_col, target in specs:
        if pid_col not in pbp_df.columns or yards_col not in pbp_df.columns:
            print(f"  (pbp missing {pid_col}/{yards_col} - {target} will be 0)")
            continue
        d = pbp_df[['game_id', pid_col, yards_col]].dropna(subset=[pid_col])
        d = d.groupby(['game_id', pid_col])[yards_col].max()
        d.index.names = ['game_id_str', 'player_id']
        series.append(d.rename(target))

    if not series:
        return None

    longest = pd.concat(series, axis=1).reset_index()
    longest['game_id'] = longest['game_id_str'].map(game_id_map)
    longest = longest.dropna(subset=['game_id'])
    longest['game_id'] = longest['game_id'].astype(int)
    return longest.drop(columns=['game_id_str'])


# Every current NFL franchise, sorted. Used to turn a team abbreviation into a
# small stable integer so game ids can be computed rather than counted.
NFL_TEAM_ORDER = {
    abbr: i
    for i, abbr in enumerate(sorted([
        'ARI', 'ATL', 'BAL', 'BUF', 'CAR', 'CHI', 'CIN', 'CLE', 'DAL', 'DEN',
        'DET', 'GB', 'HOU', 'IND', 'JAX', 'KC', 'LV', 'LAC', 'LAR', 'MIA',
        'MIN', 'NE', 'NO', 'NYG', 'NYJ', 'PHI', 'PIT', 'SF', 'SEA', 'TB',
        'TEN', 'WAS',
    ]), start=1)
}


def deterministic_game_ids(games_df):
    """
    Derive nfl_games.id from the game itself rather than from insertion order.

    Previously ids were handed out as `MAX(id) + row number`, which made them
    depend on how many rows already existed and on the order the two feeds
    (historical seasons, then the current season) happened to be loaded in. A
    game therefore got a DIFFERENT id on every reseed. That was survivable while
    nothing outside the seeder referenced a game - but a tracked bet now stores
    nfl_game_id so it can be settled against the box score, and with unstable
    ids the weekly refresh would quietly re-point every pending bet at some
    other fixture.

    The encoding packs (season, week, away, home) into one integer:

        (season - 2000) * 1_000_000 + week * 10_000 + away * 100 + home

    Two teams meet at most once per week, so this is unique. The widest value in
    practice is around 26 million, comfortably inside a 32-bit INTEGER.
    """
    season = pd.to_numeric(games_df['season'], errors='coerce')
    week = pd.to_numeric(games_df['week'], errors='coerce')
    away = games_df['away_team_abbr'].map(NFL_TEAM_ORDER)
    home = games_df['home_team_abbr'].map(NFL_TEAM_ORDER)

    unmapped = sorted(set(
        games_df.loc[away.isna(), 'away_team_abbr'].dropna().tolist()
        + games_df.loc[home.isna(), 'home_team_abbr'].dropna().tolist()
    ))
    if unmapped:
        # Fail loudly. A silent fallback here would reintroduce exactly the
        # unstable-id problem this function exists to remove.
        raise KeyError(
            f"Team abbreviations not in NFL_TEAM_ORDER: {unmapped}. "
            "Add them (or map them in TEAM_ABBR_MAP) before seeding."
        )
    if season.isna().any() or week.isna().any():
        raise ValueError("Schedule rows with a missing season or week cannot be given a stable id.")

    ids = (season - 2000) * 1_000_000 + week * 10_000 + away * 100 + home
    ids = ids.astype(int)

    duplicates = ids[ids.duplicated()].tolist()
    if duplicates:
        raise ValueError(f"Derived duplicate game ids: {sorted(set(duplicates))[:5]}")
    return ids


# Game-environment columns from the nflverse schedule, mapped to our own.
#
# These are the first model inputs that describe a game BEFORE it is played.
# Everything else the engine reads is a box score - a record of what already
# happened - which is why adding them is a different kind of change from
# reweighting history.
NFL_ENVIRONMENT_COLUMNS = {
    "spread_line": "spread_line",
    "total_line": "total_line",
    "home_moneyline": "home_moneyline",
    "away_moneyline": "away_moneyline",
    "roof": "roof",
    "surface": "surface",
    "temp": "temp",
    "wind": "wind",
    "location": "location",          # "Neutral" = international: no home-stadium forecast
    "home_rest": "home_rest",
    "away_rest": "away_rest",
}

# Columns that must NEVER be seeded, because they are outcomes.
#
# The schedule file carries `total` (the FINAL combined score) sitting right
# next to `total_line` (the posted line), and `result` next to `spread_line`.
# Seeding an outcome as if it were a pre-game input hands the model the answer
# it is being asked to predict, and the backtest would come back looking
# spectacular while the live app performed exactly as badly as before.
#
# This is a hard block rather than a comment because the two names differ by
# five characters and the failure is silent.
NFL_LEAKING_COLUMNS = {"total", "result", "overtime", "home_score", "away_score"}


def _environment_columns(schedules_df):
    """
    Which environment columns this schedule actually provides.

    Tolerant of absence: nflverse has changed column names before, and a
    missing `wind` should cost one feature rather than failing the seed. What
    it is NOT tolerant of is an outcome column reaching the environment set.
    """
    available = []
    for source in NFL_ENVIRONMENT_COLUMNS:
        if source in NFL_LEAKING_COLUMNS:
            raise ValueError(
                f"'{source}' is an OUTCOME, not a pre-game input - seeding it "
                "would leak the result into the projection. See "
                "NFL_LEAKING_COLUMNS."
            )
        if source in schedules_df.columns:
            available.append(source)

    missing = [c for c in NFL_ENVIRONMENT_COLUMNS if c not in available]
    if missing:
        print(f"  (schedule has no {', '.join(missing)} - those features are off)")
    if available:
        populated = {c: int(schedules_df[c].notna().sum()) for c in available}
        print(f"  environment columns: "
              + ", ".join(f"{c} {n}/{len(schedules_df)}"
                          for c, n in populated.items()))
    return available


# Injury-report columns, mapped from the nflverse feed to our own.
#
# Verified against the real feed (analysis/probe_injuries.py, 2022-2025:
# 23,564 rows x 17 columns) rather than guessed - the last time a column list
# here was assumed, the seed failed on a name that did not exist.
NFL_INJURY_COLUMNS = {
    "gsis_id": "player_id",
    "season": "season",
    "week": "week",
    "team": "team_abbr",
    "position": "position",
    "report_status": "report_status",
    "practice_status": "practice_status",
    "report_primary_injury": "report_primary_injury",
    "date_modified": "date_modified",
}


def _team_kickoffs(games_df, date_col):
    """{(season, week, team): kickoff (UTC)} from gameday + gametime, US Eastern.
    No time on file -> midnight Eastern that day (the conservative end)."""
    import pandas as pd
    out = {}
    has_time = "gametime" in games_df.columns
    for row in games_df.itertuples(index=False):
        day = getattr(row, date_col, None)
        if day is None or (isinstance(day, float) and pd.isna(day)):
            continue
        t = getattr(row, "gametime", None) if has_time else None
        try:
            stamp = pd.Timestamp(day)
            if stamp.tzinfo is not None:
                kick = stamp.tz_convert("UTC")
            elif isinstance(t, str) and ":" in t:
                kick = pd.Timestamp(f"{stamp.date()} {t}").tz_localize("America/New_York").tz_convert("UTC")
            else:
                kick = pd.Timestamp(stamp.date()).tz_localize("America/New_York").tz_convert("UTC")
        except (ValueError, TypeError):
            continue
        for team in (row.home_team, row.away_team):
            out[(int(row.season), int(row.week), TEAM_ABBR_MAP.get(team, team))] = kick
    return out


def _injury_as_of_safe(injuries_df, games_df):
    """
    Mark rows a BACKTEST may use, and rows it may not.

    The trap: `date_modified` can post-date kickoff. A status updated after
    the game - "left with a hamstring injury" - describes the outcome, not the
    pre-game expectation. Feeding those to a backtest would let the model see
    which players got hurt DURING the games it is predicting, and the result
    would look excellent and mean nothing. This project has already had one
    column of exactly that shape (`total`, the final combined score, sitting
    next to `total_line`, the posted line).

    Conservative on purpose:
      * modified strictly before kickoff  -> safe
      * modified at or after kickoff      -> NOT safe
      * modified unknown (25.8% of rows)  -> NOT safe

    KICKOFF = THE TEAM'S OWN GAME, date AND time (US Eastern), fixed 5 Nov
    2026. The first version took one kickoff per (season, week) - the week's
    first game DATE at midnight UTC, usually a Thursday - so Friday's final
    report (where Out/Doubtful are set for Sunday games) was almost always
    "after kickoff". Only ~5% of real absences had a usable pre-game
    designation in any backtest (docs/ABSENCE-ANALYSIS-PLAN.md, test A).
    When the schedule has no team columns, the old per-week rule remains, with
    the EARLIEST game of the week.

    Treating NULL as safe would be the convenient choice and would quietly
    readmit the whole risk on a quarter of the data. The live app does not use
    this flag at all - a report read before an unplayed game is pre-game by
    definition - so the cost of being strict here is borne only by the
    backtest, which is exactly where the strictness is wanted.
    """
    import pandas as pd

    if "date_modified" not in injuries_df.columns:
        # No timestamp at all: nothing can be SHOWN to pre-date kickoff, so
        # nothing is trusted. Said loudly because the consequence is not
        # obvious - the app carries on working (live reads ignore this flag)
        # while every backtest silently sees no injury data whatsoever.
        print("  ⚠️  the feed has no date_modified column, so no row can be "
              "proven pre-game.")
        print("     Every row is marked backtest-unsafe: the app still uses "
              "them, backtests will not.")
        return pd.Series(False, index=injuries_df.index)

    # nflverse has used both names for the kickoff date across its releases.
    date_col = next((c for c in ("gameday", "game_date", "gametime")
                     if c in games_df.columns), None)
    if date_col is None:
        print("  ⚠️  the schedule has no kickoff-date column, so injury rows "
              "cannot be checked against kickoff.")
        print("     Every row is marked backtest-unsafe.")
        return pd.Series(False, index=injuries_df.index)

    team_kick = None
    if "team" in injuries_df.columns and {"home_team", "away_team"} <= set(games_df.columns):
        team_kick = _team_kickoffs(games_df, date_col)
    if team_kick:
        norm = lambda t: TEAM_ABBR_MAP.get(t, t)  # noqa: E731
        keys = list(zip(injuries_df["season"], injuries_df["week"], injuries_df["team"].map(norm)))
        kicks = pd.Series([team_kick.get(k) for k in keys], index=injuries_df.index)
    else:
        kickoff = (games_df[["season", "week", date_col]]
                   .dropna()
                   .assign(**{date_col: lambda d: pd.to_datetime(
                       d[date_col], utc=True, errors="coerce")})
                   .groupby(["season", "week"])[date_col].min())
        keys = list(zip(injuries_df["season"], injuries_df["week"]))
        kicks = pd.Series([kickoff.get(k) for k in keys], index=injuries_df.index)
    modified = pd.to_datetime(injuries_df["date_modified"], utc=True,
                              errors="coerce")

    safe = modified.notna() & kicks.notna() & (modified < kicks)

    n = len(injuries_df)
    print(f"  backtest-safe injury rows: {int(safe.sum()):,}/{n:,} "
          f"({safe.mean() * 100:.1f}%) - the rest have no timestamp or were "
          "modified at/after kickoff")
    return safe


def load_injuries(years, games_df, upsert=False):
    """
    Seed the weekly injury report.

    Tolerant of total absence: the feed has been unavailable before, and a
    missing injury report should cost one feature rather than failing the
    whole seed. It is NOT tolerant of a missing join key, because a feed we
    cannot attach to players is worse than no feed - it looks present and
    does nothing.
    """
    print(f"\nLoading NFL injury reports for {years}...")
    try:
        injuries = nfl.import_injuries(list(years))
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠️  injury feed unavailable ({type(e).__name__}: {e})")
        print("     Availability adjustments will be inert until this loads.")
        return 0

    if injuries is None or injuries.empty:
        print("  ⚠️  injury feed returned no rows.")
        return 0

    missing_key = [c for c in ("gsis_id", "season", "week")
                   if c not in injuries.columns]
    if missing_key:
        print(f"  ⚠️  injury feed is missing {missing_key} - cannot join it to "
              "players or games. Skipping rather than seeding dead rows.")
        return 0

    available = {src: dst for src, dst in NFL_INJURY_COLUMNS.items()
                 if src in injuries.columns}
    absent = [c for c in NFL_INJURY_COLUMNS if c not in available]
    if absent:
        print(f"  (feed has no {', '.join(absent)} - those fields stay NULL)")

    # RESET THE INDEX FIRST.
    #
    # import_injuries concatenates one parquet per season without
    # ignore_index, so index labels repeat across seasons - 0, 1, 2 ... then
    # 0, 1, 2 again. Any later `.loc[some_index]` therefore returns MORE rows
    # than were asked for (6,501 requested came back as 7,367), and the
    # mismatch surfaces far from its cause as a length error on an assignment.
    injuries = injuries.reset_index(drop=True)

    df = injuries[list(available)].rename(columns=available)
    if "team_abbr" in df.columns:
        # Same codes as everywhere else ("LA" -> "LAR"), so a team's report
        # joins to its games and roster.
        df["team_abbr"] = df["team_abbr"].replace(TEAM_ABBR_MAP)

    # Safety computed on the FULL frame, before deduplicating, so the two are
    # aligned by construction rather than by a lookup that has to be correct.
    df["as_of_safe"] = _injury_as_of_safe(injuries, games_df).values

    # One row per (player, season, week). The feed carries several updates for
    # the same player-week as the week progresses; the LAST is the final
    # pre-game word, which is the one a projection should see. as_of_safe
    # rides along with whichever row survives.
    # The LAST row modified before kickoff wins when there is one; otherwise the
    # last row. A post-kickoff edit ("left with a hamstring injury") is an
    # outcome - for a game being projected it can't exist yet, and for a past
    # game it must not replace the pre-game word a backtest needs.
    if "date_modified" in df.columns:
        df = df.assign(_pre=df["as_of_safe"].astype(bool)).sort_values(["_pre", "date_modified"], na_position="first")
        df = df.drop(columns="_pre")
    df = df.drop_duplicates(subset=["player_id", "season", "week"], keep="last")

    df = df.dropna(subset=["player_id", "season", "week"])
    df["season"] = df["season"].astype(int)
    df["week"] = df["week"].astype(int)

    designations = df["report_status"].notna().sum() if "report_status" in df else 0
    print(f"  {len(df):,} player-weeks, {designations:,} carrying a designation")

    if upsert:
        before = _current_designations(df)
        upsert_dataframe(engine, "nfl_injuries", df,
                         conflict_columns=["player_id", "season", "week"])
        report_injury_changes(before, df)
    else:
        df.to_sql("nfl_injuries", engine, if_exists="append", index=False)
    return len(df)


def _current_designations(df):
    """
    {(player_id, season, week): report_status} already stored, for the
    player-weeks this run is about to write. Read BEFORE the upsert so the run
    can say what it changed.
    """
    if df.empty:
        return {}
    seasons = sorted({int(s) for s in df["season"].unique()})
    placeholders = ", ".join(str(s) for s in seasons)
    try:
        with engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT player_id, season, week, report_status FROM nfl_injuries "
                f"WHERE season IN ({placeholders})"
            )).fetchall()
    except Exception:
        return {}
    return {(r[0], int(r[1]), int(r[2])): r[3] for r in rows}


def diff_designations(before, df):
    """
    What this run changed: new designations and status changes.

    Pure (no database), so it's testable. Only rows that CARRY a designation
    are reported. A player-week that stays "no designation" isn't news.
    """
    changes = []
    status_col = df["report_status"] if "report_status" in df else None
    if status_col is None:
        return changes
    for pid, season, week, status in zip(df["player_id"], df["season"], df["week"],
                                         status_col):
        status = None if status != status else status      # NaN -> None
        key = (pid, int(season), int(week))
        old = before.get(key, "__absent__")
        if old == "__absent__":
            if status:
                changes.append((key, None, status))
        elif old != status:
            changes.append((key, old, status))
    return changes


def report_injury_changes(before, df):
    """
    Print, and write to the GitHub step summary, what the injury report
    changed since the last run.

    This is the measurement that decides the refresh schedule. The extra
    evening runs exist on the bet that nflverse republishes injuries more than
    once a day. If a week of runs shows them never changing anything, they
    can go.
    """
    changes = diff_designations(before, df)
    newly = sum(1 for _, old, _ in changes if old is None)
    moved = len(changes) - newly
    print(f"  injury report changes since last run: {newly} new designation(s), "
          f"{moved} status change(s)")
    notable = [c for c in changes if c[2] in ("Out", "Doubtful") or c[1] in ("Out", "Doubtful")]
    for (pid, season, week), old, new in notable[:15]:
        print(f"    {pid} wk{week}: {old or '-'} -> {new or 'cleared'}")

    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with open(summary, "a") as fh:
                fh.write("\n### Injury report\n\n| | |\n|---|---|\n")
                fh.write(f"| New designations | {newly} |\n")
                fh.write(f"| Status changes | {moved} |\n")
        except OSError:
            pass
    return changes


def seed_injuries_only():
    """
    Refresh the current season's injury report and nothing else.

    Cheap - one small file, no box scores, no play-by-play - so it can run
    several times a week without the cost of a full refresh. Scheduled on
    injury-report evenings and Sunday morning; see weekly-refresh.yml.
    """
    ensure_schema()
    schedule = load_full_schedule()
    years = [NFL_CURRENT_SEASON]
    if not _injury_history_refreshed():
        # One time, after the kickoff fix (5 Nov 2026): recompute every
        # season's backtest-safety flag. Small files; then back to one season.
        years = list(range(NFL_CURRENT_SEASON - 5, NFL_CURRENT_SEASON + 1))
        print(f"  one-time injury history refresh for the per-team kickoff fix: {years}")
    n = load_injuries(years, schedule[schedule["season"].isin(years)], upsert=True)
    if len(years) > 1:
        _mark_injury_history_refreshed()
    return n


INJURY_SAFETY_MARKER = "marker:nfl_injury_safety_v2"


def _injury_history_refreshed() -> bool:
    try:
        from hub.cache import HubCache
        from database.db_updater import SessionLocal
        db = SessionLocal()
        try:
            return db.get(HubCache, INJURY_SAFETY_MARKER) is not None
        finally:
            db.close()
    except Exception:  # noqa: BLE001 - no marker table: do the refresh
        return False


def _mark_injury_history_refreshed():
    from datetime import datetime as _dt, timezone as _tz
    from hub.cache import HubCache
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        db.merge(HubCache(key=INJURY_SAFETY_MARKER, payload="{}", computed_at=_dt.now(_tz.utc)))
        db.commit()
    finally:
        db.close()


def process_and_load_data(weekly_df, schedules_df, pbp_df, teams_df, is_update=False, upsert=False):
    """Helper function to process and load all game, player, and team stat dataframes."""
    # An empty SCHEDULE means there is nothing to load at all. An empty WEEKLY
    # is different and entirely normal: between the schedule release and week 1
    # there are fixtures but no box scores. Those fixtures are exactly what the
    # matchup screen runs on, so they must still be written - the old combined
    # check skipped them and left the app with no upcoming games.
    if schedules_df.empty:
        print("Skipping data processing - no schedule rows.")
        return

    print("Loading games...")
    base_cols = ['game_id', 'season', 'week', 'gameday', 'home_team', 'away_team',
                 'home_score', 'away_score']

    env_cols = _environment_columns(schedules_df)
    # Kickoff time ("20:15", US Eastern wall clock). Optional: older schedule
    # files lack it, and a missing column must cost the feature, not the seed.
    if 'gametime' in schedules_df.columns:
        schedules_df = schedules_df.assign(kickoff_time=schedules_df['gametime'])
        env_cols = env_cols + ['kickoff_time']
    games_df = schedules_df[base_cols + env_cols].drop_duplicates(subset=['game_id'])
    games_df.rename(columns={'game_id': 'game_id_str', 'gameday': 'game_date', 'home_team': 'home_team_abbr', 'away_team': 'away_team_abbr'}, inplace=True)
    games_df['home_team_abbr'] = games_df['home_team_abbr'].replace(TEAM_ABBR_MAP)
    games_df['away_team_abbr'] = games_df['away_team_abbr'].replace(TEAM_ABBR_MAP)
    
    games_df['id'] = deterministic_game_ids(games_df)

    game_id_map = pd.Series(games_df.id.values, index=games_df.game_id_str).to_dict()
    games_to_load = games_df[
        ['id', 'game_id_str', 'season', 'week', 'game_date',
         'home_team_abbr', 'away_team_abbr', 'home_score', 'away_score']
        + env_cols
    ]
    _write(games_to_load, 'nfl_games', ['id'], upsert)
    if weekly_df.empty:
        print(f"Loaded {len(games_to_load)} games (fixtures only - no stats released yet).")
        return
    print(f"Loaded {len(games_to_load)} games.")

    print("Loading player stats...")
    stats_df = weekly_df.copy()
    
    game_lookup = games_df.melt(
        id_vars=['id', 'season', 'week'],
        value_vars=['home_team_abbr', 'away_team_abbr'],
        var_name='_home_away',
        value_name='team_abbr'
    )[['season', 'week', 'team_abbr', 'id']].rename(columns={'id': 'game_id'})

    # --- FIX: Handle inconsistent column names for the player's team ---
    if 'recent_team' in stats_df.columns:
        team_col = 'recent_team'
    elif 'team' in stats_df.columns:
        team_col = 'team'
    else:
        raise KeyError("Could not find a team column ('recent_team' or 'team') in the weekly stats data.")

    stats_df[team_col] = stats_df[team_col].replace(TEAM_ABBR_MAP)

    # The current-season feed (stats_player_week_YYYY.parquet) already carries
    # its own game_id and sometimes team_abbr; import_weekly_data, used for the
    # historical seasons, does not. Left in place, those collide with the
    # columns merged in from game_lookup and pandas renames both to
    # game_id_x / game_id_y - so the later dropna(subset=['game_id']) raises
    # KeyError: ['game_id'] and only the live season fails. Drop the source's
    # copies so the merge yields exactly one game_id.
    collisions = [c for c in ('game_id', 'team_abbr') if c in stats_df.columns]
    if collisions:
        print(f"  (dropping source columns that collide with the game lookup: {collisions})")
        stats_df = stats_df.drop(columns=collisions)

    stats_with_game_id = pd.merge(
        stats_df, game_lookup,
        how='left',
        left_on=['season', 'week', team_col],
        right_on=['season', 'week', 'team_abbr']
    )
    
    stats_with_game_id.dropna(subset=['game_id', 'player_id'], inplace=True)
    stats_with_game_id['game_id'] = stats_with_game_id['game_id'].astype(int)

    # Target DB column -> candidate source names, in preference order.
    #
    # The two feeds do NOT share a schema. import_weekly_data (historical
    # seasons) and the stats_player_week parquet (current season) name several
    # fields differently - notably interceptions vs passing_interceptions. The
    # previous single-name mapping silently dropped anything it couldn't find,
    # so a renamed column became an all-zeros stat with no error: every QB
    # projected ~0 INTs because the current-season feed never populated it.
    stats_columns_map = {
        'player_id': ('player_id',),
        'game_id': ('game_id',),
        'team_abbr': ('team_abbr',),
        # Not a DB column - used only to decide which snap-count rows are
        # projectable players, then dropped before insert.
        '_position': ('position', 'player_position'),
        'pass_attempts': ('attempts', 'passing_attempts'),
        'pass_completions': ('completions', 'passing_completions'),
        'passing_yards': ('passing_yards',),
        'passing_tds': ('passing_tds',),
        'interceptions': ('passing_interceptions', 'interceptions'),
        'rushing_attempts': ('carries', 'rushing_attempts'),
        'rushing_yards': ('rushing_yards',),
        'rushing_tds': ('rushing_tds',),
        'fumbles_lost': ('rushing_fumbles_lost', 'fumbles_lost'),
        'targets': ('targets',),
        'receptions': ('receptions',),
        'receiving_yards': ('receiving_yards',),
        'receiving_tds': ('receiving_tds',),
        # Kicking. The two feeds disagree here as they do elsewhere: the modern
        # stats_player_week parquet uses fg_made/fg_att, older releases use the
        # spelled-out names. Note the legacy player_stats release omitted
        # kickers entirely, so seasons on that path will have no kicking rows -
        # the WARNING below names any column that found no source.
        'field_goals_made': ('fg_made', 'field_goals_made'),
        'field_goals_attempted': ('fg_att', 'field_goals_attempted'),
        'extra_points_made': ('pat_made', 'extra_points_made'),
        'extra_points_attempted': ('pat_att', 'extra_points_attempted'),
    }

    stats_to_load = pd.DataFrame(index=stats_with_game_id.index)
    unmapped = []
    for target, candidates in stats_columns_map.items():
        source = next((c for c in candidates if c in stats_with_game_id.columns), None)
        if source is None:
            unmapped.append(f"{target} (tried: {', '.join(candidates)})")
            continue
        stats_to_load[target] = stats_with_game_id[source]

    if unmapped:
        # Loud, because the failure mode is a silently zeroed stat rather than
        # a crash - exactly what hid the interceptions bug.
        print("  WARNING: no source column found for:")
        for entry in unmapped:
            print(f"    - {entry}")

    for col in stats_to_load.columns:
        if col not in ['player_id', 'game_id', 'team_abbr', '_position']:
             stats_to_load[col] = pd.to_numeric(stats_to_load[col], errors='coerce').fillna(0)

    # Real longest-play values, computed from pbp rather than mislabelled totals.
    longest = longest_plays_from_pbp(pbp_df, game_id_map)
    if longest is not None:
        stats_to_load = stats_to_load.merge(longest, on=['player_id', 'game_id'], how='left')
    for col in ('longest_pass', 'longest_rush', 'longest_reception'):
        if col not in stats_to_load.columns:
            stats_to_load[col] = 0
        stats_to_load[col] = pd.to_numeric(stats_to_load[col], errors='coerce').fillna(0)

    # Attach offensive snaps, then drop true DNPs.
    #
    # The two feeds disagree on who gets a row: import_weekly_data (historical)
    # only includes players who did something, while stats_player_week (current
    # season) includes every rostered player - ~750 empty rows per week vs ~20.
    # Left in, those zeros enter a player's own recent-form window, so an
    # inactive week silently drags his projection down, and only for the
    # current season.
    #
    # A stat-only filter would also discard genuine appearances - a receiver
    # who played 40 snaps and wasn't targeted really did play, and that zero is
    # information. Snaps separate the two cases; a stat-only fallback applies
    # wherever snap data is missing.
    seasons_present = sorted(games_df['season'].dropna().unique().tolist())
    snaps = load_snap_counts(seasons_present)
    if snaps is not None:
        snaps = snaps.merge(
            games_df[['game_id_str', 'id']].rename(columns={'id': 'game_id'}),
            on='game_id_str', how='inner',
        ).drop(columns=['game_id_str'])
        snaps = snaps.groupby(['player_id', 'game_id'], as_index=False)['offense_snaps'].max()
        stats_to_load = stats_to_load.merge(snaps, on=['player_id', 'game_id'], how='left')
    if 'offense_snaps' not in stats_to_load.columns:
        stats_to_load['offense_snaps'] = 0.0
    stats_to_load['offense_snaps'] = pd.to_numeric(
        stats_to_load['offense_snaps'], errors='coerce').fillna(0)

    # "Did this player do anything?" - the test that decides whether a row is
    # worth keeping.
    #
    # This list MUST cover every stat the app projects. It originally covered
    # only passing, rushing and receiving, which silently deleted almost every
    # kicker: a kicker who goes 3/3 on field goals has zero in all of those,
    # and zero OFFENSIVE snaps too (he is a special-teams player), so both
    # halves of the keep test said no. 16 games of the 2026 season produced
    # exactly ONE kicker stat line instead of ~32 - and the seeder reported
    # success, because dropping rows is what this filter is for.
    #
    # Targets are here for the same reason: a receiver targeted three times
    # with no catch has a real, bettable line and zero in every other column.
    activity_cols = [c for c in (
        'pass_attempts', 'pass_completions', 'passing_yards', 'passing_tds',
        'interceptions', 'rushing_attempts', 'rushing_yards', 'rushing_tds',
        'targets', 'receptions', 'receiving_yards', 'receiving_tds',
        'fumbles_lost',
        'field_goals_made', 'field_goals_attempted',
        'extra_points_made', 'extra_points_attempted',
    ) if c in stats_to_load.columns]

    if activity_cols:
        had_stats = stats_to_load[activity_cols].abs().sum(axis=1) > 0

        # Snaps only rescue a row if the player is someone we project. Snap
        # counts cover linemen too, and keeping them would add ~5 unprojectable
        # players per team per game.
        played = stats_to_load['offense_snaps'] > 0
        if '_position' in stats_to_load.columns:
            played = played & stats_to_load['_position'].isin(SKILL_POSITIONS)
        else:
            print("  (no position column - snaps cannot be limited to skill positions)")
            played = pd.Series(False, index=stats_to_load.index)

        keep = had_stats | played
        rescued = int((~had_stats & keep).sum())
        dropped = int((~keep).sum())
        if dropped or rescued:
            print(f"  (dropped {dropped:,} DNP rows; kept {rescued:,} played-but-no-stat rows)")

        # Show which positions were rescued, and which had snaps but were
        # excluded by SKILL_POSITIONS. A skill position appearing in the
        # excluded list means the feed labels it differently than expected
        # (e.g. HB vs RB) and it is being dropped by mistake.
        if '_position' in stats_to_load.columns:
            resc = stats_to_load.loc[~had_stats & keep, '_position'].value_counts()
            if not resc.empty:
                print(f"    rescued by position: {resc.head(8).to_dict()}")
            excluded = stats_to_load.loc[
                (stats_to_load['offense_snaps'] > 0) & ~keep, '_position'
            ].value_counts()
            if not excluded.empty:
                print(f"    had snaps but excluded: {excluded.head(8).to_dict()}")

        stats_to_load = stats_to_load[keep]

    # pandas silently suffixes colliding merge columns to _x/_y, which would
    # drop team_abbr from cols_to_use and insert NULLs with no error at all.
    if 'team_abbr' not in stats_to_load.columns:
        print("  WARNING: team_abbr missing from stats_to_load - it will insert as NULL.")

    stats_to_load = stats_to_load.drop(columns=['_position'], errors='ignore')
    _write(stats_to_load, 'nfl_player_game_stats', ['player_id', 'game_id'], upsert)

    # Verify against the DB rather than trusting the row count we handed to
    # pandas - the previous run reported loading 19,400 rows that never landed.
    with engine.connect() as conn:
        total = conn.execute(text("SELECT COUNT(*) FROM nfl_player_game_stats")).scalar()
        with_team = conn.execute(text("SELECT COUNT(team_abbr) FROM nfl_player_game_stats")).scalar()
    print(f"Loaded {len(stats_to_load)} NFL player stat lines "
          f"-> table now holds {total} rows ({with_team} with team_abbr).")
    
    print("Aggregating and loading NFL team stats...")
    if not pbp_df.empty:
        pbp_df.dropna(subset=['posteam'], inplace=True)
        team_stats = pbp_df.groupby(['game_id', 'posteam']).agg(
            total_yards=('yards_gained', 'sum'),
            passing_yards=('passing_yards', 'sum'),
            rushing_yards=('rushing_yards', 'sum'),
            sacks=('sack', 'sum'),
            interceptions_forced=('interception', 'sum')
        ).reset_index()
        team_stats.rename(columns={'posteam': 'team_abbr', 'game_id': 'game_id_str'}, inplace=True)
        # Play-by-play writes the Rams as "LA"; games, players and teams are
        # all normalised to "LAR" (TEAM_ABBR_MAP). Without this the Rams'
        # team rows matched no team id and no home/away side, so every Rams
        # team market projected from nothing - TEAM_POINTS 0 (reported Oct
        # 2026, PHI @ LAR). Same for any other relocated/renamed code.
        team_stats['team_abbr'] = team_stats['team_abbr'].replace(TEAM_ABBR_MAP)
        team_stats['game_id'] = team_stats['game_id_str'].map(game_id_map)
        team_stats.dropna(subset=['game_id'], inplace=True)
        team_stats['game_id'] = team_stats['game_id'].astype(int)

        game_scores = games_df[['id', 'home_team_abbr', 'away_team_abbr', 'home_score', 'away_score']]
        team_stats = pd.merge(team_stats, game_scores, left_on='game_id', right_on='id')
        team_stats['points_for'] = team_stats.apply(lambda row: row['home_score'] if row['team_abbr'] == row['home_team_abbr'] else row['away_score'], axis=1)
        team_stats['points_against'] = team_stats.apply(lambda row: row['away_score'] if row['team_abbr'] == row['home_team_abbr'] else row['home_score'], axis=1)

        team_id_map = pd.Series(teams_df.id.values, index=teams_df.team_abbr).to_dict()
        team_stats['team_id'] = team_stats['team_abbr'].map(team_id_map)
        unmapped = sorted(team_stats.loc[team_stats['team_id'].isna(), 'team_abbr'].unique())
        if unmapped:
            # Loud, not silent: a team with no id has no team markets at all.
            print(f"  WARNING: team codes with no team id (dropped): {unmapped} - add them to TEAM_ABBR_MAP")
        team_stats = team_stats.dropna(subset=['team_id'])
        team_stats['team_id'] = team_stats['team_id'].astype(int)

        # What a team ALLOWED is what the other side gained in the same game.
        #
        # nfl_team_game_stats has declared yards_allowed, passing_yards_allowed
        # and rushing_yards_allowed since the schema was written, but they were
        # never in the insert list - so every row ever loaded had them NULL.
        # Two things were quietly broken by that: the YARDS_ALLOWED /
        # PASSING_YARDS_ALLOWED / RUSHING_YARDS_ALLOWED markets projected from
        # nothing, and the opponent-defence adjustment read empty columns and
        # returned a neutral multiplier for every NFL game.
        # Sacks and interceptions too. Play-by-play credits them to the
        # OFFENSE (posteam), so the per-posteam sums above are sacks TAKEN and
        # interceptions THROWN. The SACKS / INTERCEPTIONS_FORCED markets are
        # the defence's - which is the other side's sum. (Stored the wrong
        # way round until Oct 2026; a full rebuild corrects past seasons.)
        opponent = team_stats[['game_id', 'team_abbr', 'total_yards',
                               'passing_yards', 'rushing_yards',
                               'sacks', 'interceptions_forced']].rename(columns={
            'team_abbr': '_opp_abbr',
            'total_yards': 'yards_allowed',
            'passing_yards': 'passing_yards_allowed',
            'rushing_yards': 'rushing_yards_allowed',
            'sacks': '_sacks_made',
            'interceptions_forced': '_ints_made',
        })
        team_stats = team_stats.merge(opponent, on='game_id', how='left')
        # The merge pairs every team in a game with BOTH sides, including
        # itself. Keep only the other one.
        team_stats = team_stats[team_stats['team_abbr'] != team_stats['_opp_abbr']]
        team_stats['sacks'] = team_stats['_sacks_made']
        team_stats['interceptions_forced'] = team_stats['_ints_made']

        missing_allowed = team_stats['yards_allowed'].isna().sum()
        if missing_allowed:
            print(f"  WARNING: {missing_allowed:,} team-games have no opponent row "
                  "- their allowed columns will be NULL.")

        final_team_stats = team_stats[[
            'team_id', 'game_id', 'points_for', 'points_against',
            'total_yards', 'passing_yards', 'rushing_yards',
            'yards_allowed', 'passing_yards_allowed', 'rushing_yards_allowed',
            'sacks', 'interceptions_forced',
        ]]
        _write(final_team_stats, 'nfl_team_game_stats', ['team_id', 'game_id'], upsert)
        print(f"Loaded {len(final_team_stats)} NFL team stat lines "
              f"(incl. yards allowed).")

def load_full_schedule():
    """
    Every scheduled game nflverse knows about, including ones not yet played.

    Preseason is dropped. Nobody prices props on it, its box scores would skew
    projections toward third-string usage, and a PRE game can share a
    (season, week, away, home) key with a REG game - which would collide with a
    derived game id.
    """
    schedule = pd.read_csv(NFL_GAMES_CSV)
    if 'game_type' in schedule.columns:
        before = len(schedule)
        schedule = schedule[schedule['game_type'].astype(str).str.upper() != 'PRE']
        dropped = before - len(schedule)
        if dropped:
            print(f"  (excluded {dropped:,} preseason games)")
    return schedule


def load_modern_season(season, schedule, teams_df, upsert=False):
    """
    One post-legacy season from the nflverse parquet releases.

    Returns True if anything was loaded. A season whose files don't exist yet
    (the schedule is published months before week 1) is a normal state, not an
    error - so it's reported and skipped rather than raised.
    """
    season_schedule = schedule[schedule['season'] == season]
    if season_schedule.empty:
        print(f"  {season}: not in the schedule file yet - skipping.")
        return False

    played = season_schedule['home_score'].notna().sum()
    print(f"  {season}: {len(season_schedule)} games in the schedule, {played} played.")

    weekly, pbp = pd.DataFrame(), pd.DataFrame()
    try:
        weekly = pd.read_parquet(
            f"{NFLVERSE_RELEASES}/stats_player/stats_player_week_{season}.parquet"
        )
        pbp = pd.read_parquet(
            f"{NFLVERSE_RELEASES}/pbp/play_by_play_{season}.parquet"
        )
    except Exception as e:
        # The schedule exists but no games have been played, so the stats
        # releases for this season haven't been cut. Load the fixtures anyway:
        # that's what the matchup screen needs.
        print(f"  {season}: no stats release yet ({type(e).__name__}) - loading fixtures only.")

    try:
        process_and_load_data(weekly, season_schedule, pbp, teams_df,
                              is_update=True, upsert=upsert)
        return True
    except Exception as e:
        import traceback
        print(f"  {season}: load failed: {type(e).__name__}: {e}")
        traceback.print_exc()
        # Hand the reason back so the caller can report it. Swallowing it here
        # and letting a generic guard fire upstream produced a message that
        # blamed the season window for what was actually a database error.
        load_modern_season.last_error = f"{type(e).__name__}: {e}"
        return False


def seed_football(mode="auto"):
    """
    Load NFL data.

    mode="full"         truncate and rebuild every season from scratch
    mode="incremental"  refresh only the current season, in place
    mode="auto"         incremental when the history is already there (default)

    Incremental is the important one. A full rebuild re-downloads six seasons
    of play-by-play - roughly 1.5-2GB in pandas - to rewrite rows that have not
    changed since 2021, and it truncates FIRST, so a crash partway through
    leaves an empty database. That is exactly what happened on 15 September:
    the seed was OOM-killed sixty seconds in and the NFL tables stayed empty
    for two days.

    An incremental run fetches one season, writes with ON CONFLICT DO UPDATE,
    and never deletes anything. A failure leaves yesterday's data in place.

    Full rebuilds are still needed when the schema gains a column that has to
    be backfilled, or when the season window moves - choose_mode() detects the
    second case on its own.
    """
    expected = list(range(NFL_CURRENT_SEASON - 5, NFL_CURRENT_SEASON + 1))
    ensure_schema()
    mode = choose_mode(mode, expected)

    if mode == "incremental":
        return _seed_football_incremental()
    return _seed_football_full(expected)


def _seed_football_full(all_years):
    truncate_tables()

    legacy_years = [y for y in all_years if y <= LAST_LEGACY_WEEKLY_SEASON]
    modern_years = [y for y in all_years if y > LAST_LEGACY_WEEKLY_SEASON]

    print(f"FULL REBUILD. Current NFL season: {NFL_CURRENT_SEASON}")
    print(f"  legacy feed (import_weekly_data): {legacy_years}")
    print(f"  parquet releases:                 {modern_years}")

    teams_df = load_teams_and_players(all_years)

    if legacy_years:
        print(f"\nFetching historical NFL data for seasons: {legacy_years}...")
        process_and_load_data(
            nfl.import_weekly_data(legacy_years),
            nfl.import_schedules(legacy_years),
            nfl.import_pbp_data(legacy_years),
            teams_df,
        )

    schedule = None
    if modern_years:
        print("\nFetching schedule and recent seasons...")
        schedule = load_full_schedule()
        for season in sorted(modern_years):
            load_modern_season(season, schedule, teams_df)

    # Injuries for EVERY season, not just the modern ones.
    #
    # The split above exists because the box-score feeds changed format; the
    # injury feed did not, and covers the full window. Loading only the modern
    # years was wrong in a way that hid itself: the app worked fine (it only
    # ever reads the current week) while analysis/validate_availability.py had
    # no history to fit on and would have reported "not enough data" as though
    # that were a finding about the effect.
    #
    # It also matters for `date_modified`, which the 2026 file omits entirely.
    # Fetching the seasons together means the column is present, so the older
    # rows keep real timestamps and only the untimestamped ones are held back
    # from backtests - rather than every row being marked unsafe because one
    # season lacked the column.
    if schedule is None:
        schedule = load_full_schedule()
    load_injuries(all_years, schedule[schedule["season"].isin(all_years)])

    reconcile_player_teams()
    _report_state()


def _seed_football_incremental():
    """
    Refresh the current season only, in place.

    Nothing is deleted, so a failure here is a no-op rather than an outage.
    The whole season is re-fetched rather than just the newest week: the NFL
    issues stat corrections days after a game, and nflverse revises earlier
    weeks to match. One season is small enough that re-reading it costs
    seconds, and it means a correction is never missed.
    """
    print(f"INCREMENTAL REFRESH of the {NFL_CURRENT_SEASON} season.")
    print("  Nothing is deleted; existing rows are updated in place.")

    # Rosters still cover the full window - they are how a player's current
    # team is resolved, and they're small.
    teams_df = load_teams_and_players(
        list(range(NFL_CURRENT_SEASON - 5, NFL_CURRENT_SEASON + 1)), upsert=True
    )

    schedule = load_full_schedule()
    load_modern_season.last_error = None
    loaded = load_modern_season(NFL_CURRENT_SEASON, schedule, teams_df, upsert=True)

    # Injuries refresh with the season, so the weekly job keeps the
    # availability data current without a separate manual pull. Upsert, not
    # append: a player-week's designation changes through the week (Friday
    # Questionable becomes Sunday Out) and the latest word must replace the
    # earlier one rather than accumulate beside it.
    load_injuries([NFL_CURRENT_SEASON],
                  schedule[schedule["season"] == NFL_CURRENT_SEASON],
                  upsert=True)

    if not loaded:
        reason = getattr(load_modern_season, "last_error", None)
        if reason:
            raise RuntimeError(
                f"Incremental refresh of {NFL_CURRENT_SEASON} failed: {reason}"
            )
        raise RuntimeError(
            f"{NFL_CURRENT_SEASON} is not in the schedule file yet, so there is "
            "nothing to refresh. Run with --full if the season window has moved."
        )

    reconcile_player_teams()
    _report_state()


def _report_state():
    with engine.connect() as conn:
        upcoming = conn.execute(text(
            "SELECT COUNT(*) FROM nfl_games WHERE home_score IS NULL"
        )).scalar()
        latest = conn.execute(text("SELECT MAX(season) FROM nfl_games")).scalar()
        games = conn.execute(text("SELECT COUNT(*) FROM nfl_games")).scalar()
        stats = conn.execute(text("SELECT COUNT(*) FROM nfl_player_game_stats")).scalar()

    print(f"\nnfl_games: {games:,}   player stats: {stats:,}")
    print(f"Latest season: {latest}. Unplayed fixtures: {upcoming}.")
    if not upcoming:
        print("⚠️  No upcoming fixtures - the matchup screen will fall back to "
              "the most recent completed slate.")
    print("\n--- Football Data Seed Finished ---\n")


def seed_database(sports=("football", "basketball"), mode="auto"):
    """
    Main seeding function called by the API.

    Each sport is seeded in its own failure domain: they read from completely
    independent sources (football pulls from nflverse over the network,
    basketball reads local CSVs) and write to non-overlapping tables, so a
    failure in one says nothing about the other. Previously an exception in
    seed_football() propagated immediately and basketball never ran, which
    meant one bad season URL left the entire database empty.

    Returns a per-sport results dict so callers can report partial success.
    """
    print("🌱 Starting database seeding...")
    results = {}

    for sport in sports:
        try:
            if sport == "football":
                # "auto" so a scheduled refresh is incremental, but an empty
                # database still gets a full load.
                seed_football(mode=mode)
            elif sport == "basketball":
                from database import basketball_seeder
                basketball_seeder.seed_basketball()
            else:
                raise ValueError(f"Unknown sport '{sport}'")
            results[sport] = {"status": "ok", "error": None}
            print(f"✅ {sport.capitalize()} seeding completed successfully!")
        except Exception as e:
            results[sport] = {"status": "failed", "error": str(e)}
            print(f"❌ {sport.capitalize()} seeding failed: {e}")
            traceback.print_exc()

    failed = [s for s, r in results.items() if r["status"] == "failed"]
    if failed:
        print(f"⚠️  Seeding finished with failures: {', '.join(failed)}")
    else:
        print("✅ Database seeding completed successfully!")

    return results

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Seed NFL data. Defaults to an incremental refresh of the "
                    "current season when the history is already loaded."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--full", action="store_const", const="full", dest="mode",
                       help="Truncate and rebuild every season. Needed after a "
                            "schema change that has to be backfilled.")
    group.add_argument("--injuries-only", action="store_const", const="injuries",
                       dest="mode",
                       help="Refresh only the current season's injury report. "
                            "Cheap; used by the evening runs.")
    group.add_argument("--incremental", action="store_const", const="incremental",
                       dest="mode",
                       help="Force the current-season refresh even if seasons "
                            "are missing.")
    parser.set_defaults(mode="auto")
    args = parser.parse_args()

    if args.mode == "injuries":
        seed_injuries_only()
    else:
        seed_football(mode=args.mode)


        