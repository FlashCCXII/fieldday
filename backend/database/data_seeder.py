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
from football.models import NFLTeam, NFLPlayer, NFLGame, NFLPlayerGameStats, NFLTeamGameStats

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

# nflverse data availability:
# - Rosters, pbp, stats_player_week: 2025 exists (2025-26 season)
# - nfl_data_py import_weekly_data uses player_stats release: only through 2024
# - System date may be 2026; use 2025 as current NFL season year
NFL_CURRENT_SEASON = 2025  # 2025-26 season; 2026 season hasn't started

# --- Data Normalization Mapping ---
TEAM_ABBR_MAP = {
    "ARZ": "ARI", "HST": "HOU", "CLV": "CLE", "BLT": "BAL",
    "OAK": "LV", "SD": "LAC", "STL": "LAR", "SL": "LAR", "LA": "LAR",
}

# --- Seeding Logic ---

def create_and_clean_tables():
    """Ensures tables exist and truncates them for a clean seed."""
    print("Ensuring NFL tables exist and clearing old data...")
    Base.metadata.create_all(bind=engine, tables=[
        NFLTeam.__table__, NFLPlayer.__table__, NFLGame.__table__, 
        NFLPlayerGameStats.__table__, NFLTeamGameStats.__table__
    ])
    with engine.connect() as connection:
        with connection.begin():
            # Lightweight schema reconciliation. There's no migration tool in
            # this project, and Base.metadata.create_all() only creates missing
            # TABLES - it never adds a column to a table that already exists.
            # Without this, every new column means a manual ALTER before the
            # seed will run, and the failure surfaces as an opaque
            # "column does not exist" error mid-insert.
            for column_ddl in (
                "ALTER TABLE nfl_player_game_stats ADD COLUMN IF NOT EXISTS team_abbr VARCHAR",
                "ALTER TABLE nfl_player_game_stats ADD COLUMN IF NOT EXISTS offense_snaps DOUBLE PRECISION",
                "CREATE INDEX IF NOT EXISTS ix_nfl_player_game_stats_team_abbr "
                "ON nfl_player_game_stats (team_abbr)",
            ):
                connection.execute(text(column_ddl))

            connection.execute(text("TRUNCATE TABLE nfl_team_game_stats, nfl_player_game_stats, nfl_games, nfl_players, nfl_teams RESTART IDENTITY CASCADE;"))
    print("NFL tables are clean and ready.")

def load_teams_and_players(years_to_fetch):
    """Loads foundational team and player data for the specified years."""
    print("Loading NFL teams...")
    teams_df = nfl.import_team_desc()
    current_teams = ['ARI', 'ATL', 'BAL', 'BUF', 'CAR', 'CHI', 'CIN', 'CLE', 'DAL', 'DEN', 'DET', 'GB', 'HOU', 'IND', 'JAX', 'KC', 'LV', 'LAC', 'LAR', 'MIA', 'MIN', 'NE', 'NO', 'NYG', 'NYJ', 'PHI', 'PIT', 'SF', 'SEA', 'TB', 'TEN', 'WAS']
    teams_df = teams_df[teams_df['team_abbr'].isin(current_teams)]
    teams_df = teams_df[['team_abbr', 'team_name', 'team_conf', 'team_division']]
    teams_df['id'] = range(1, len(teams_df) + 1)
    teams_df.to_sql('nfl_teams', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(teams_df)} NFL teams.")

    print("Loading all players from the last 5+ seasons...")
    rosters_df = nfl.import_seasonal_rosters(years_to_fetch)
    players_df = rosters_df[['player_id', 'player_name', 'position', 'team']].drop_duplicates(subset=['player_id'])
    players_df.rename(columns={'player_id': 'id', 'player_name': 'display_name', 'team': 'team_abbr'}, inplace=True)
    players_df['team_abbr'] = players_df['team_abbr'].replace(TEAM_ABBR_MAP)
    players_df.to_sql('nfl_players', con=engine, if_exists='append', index=False)
    print(f"Loaded {len(players_df)} players.")
    return teams_df



# Positions whose props this app actually projects. Snap counts cover the whole
# roster, so filtering on snaps alone would retain five offensive linemen per
# team per game - players with snaps but no projectable stat.
SKILL_POSITIONS = {"QB", "RB", "FB", "WR", "TE"}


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


def process_and_load_data(weekly_df, schedules_df, pbp_df, teams_df, is_update=False):
    """Helper function to process and load all game, player, and team stat dataframes."""
    if weekly_df.empty or schedules_df.empty:
        print("Skipping data processing due to empty dataframes.")
        return

    print("Loading games...")
    games_df = schedules_df[['game_id', 'season', 'week', 'gameday', 'home_team', 'away_team', 'home_score', 'away_score']].drop_duplicates(subset=['game_id'])
    games_df.rename(columns={'game_id': 'game_id_str', 'gameday': 'game_date', 'home_team': 'home_team_abbr', 'away_team': 'away_team_abbr'}, inplace=True)
    games_df['home_team_abbr'] = games_df['home_team_abbr'].replace(TEAM_ABBR_MAP)
    games_df['away_team_abbr'] = games_df['away_team_abbr'].replace(TEAM_ABBR_MAP)
    
    with engine.connect() as conn:
        max_id = conn.execute(text("SELECT MAX(id) FROM nfl_games")).scalar() or 0
        games_df['id'] = range(max_id + 1, len(games_df) + max_id + 1)

    game_id_map = pd.Series(games_df.id.values, index=games_df.game_id_str).to_dict()
    games_to_load = games_df[['id', 'game_id_str', 'season', 'week', 'game_date', 'home_team_abbr', 'away_team_abbr', 'home_score', 'away_score']]
    games_to_load.to_sql('nfl_games', con=engine, if_exists='append', index=False)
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
        'receptions': ('receptions',),
        'receiving_yards': ('receiving_yards',),
        'receiving_tds': ('receiving_tds',),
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

    activity_cols = [c for c in (
        'pass_attempts', 'pass_completions', 'passing_yards', 'passing_tds',
        'interceptions', 'rushing_attempts', 'rushing_yards', 'rushing_tds',
        'receptions', 'receiving_yards', 'receiving_tds', 'fumbles_lost',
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
    stats_to_load.to_sql('nfl_player_game_stats', con=engine, if_exists='append', index=False)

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
        team_stats['game_id'] = team_stats['game_id_str'].map(game_id_map)
        team_stats.dropna(subset=['game_id'], inplace=True)
        team_stats['game_id'] = team_stats['game_id'].astype(int)

        game_scores = games_df[['id', 'home_team_abbr', 'away_team_abbr', 'home_score', 'away_score']]
        team_stats = pd.merge(team_stats, game_scores, left_on='game_id', right_on='id')
        team_stats['points_for'] = team_stats.apply(lambda row: row['home_score'] if row['team_abbr'] == row['home_team_abbr'] else row['away_score'], axis=1)
        team_stats['points_against'] = team_stats.apply(lambda row: row['away_score'] if row['team_abbr'] == row['home_team_abbr'] else row['home_score'], axis=1)

        team_id_map = pd.Series(teams_df.id.values, index=teams_df.team_abbr).to_dict()
        team_stats['team_id'] = team_stats['team_abbr'].map(team_id_map)
        
        final_team_stats = team_stats[['team_id', 'game_id', 'points_for', 'points_against', 'total_yards', 'passing_yards', 'rushing_yards', 'sacks', 'interceptions_forced']]
        final_team_stats.to_sql('nfl_team_game_stats', con=engine, if_exists='append', index=False)
        print(f"Loaded {len(final_team_stats)} NFL team stat lines.")

def seed_football():
    """Performs the entire football data seeding process."""
    create_and_clean_tables()
    
    # nfl_data_py import_weekly_data uses player_stats: only through 2024
    historical_years = [y for y in range(NFL_CURRENT_SEASON - 5, NFL_CURRENT_SEASON) if y <= 2024]
    roster_years = [y for y in range(NFL_CURRENT_SEASON - 5, NFL_CURRENT_SEASON + 1) if y <= NFL_CURRENT_SEASON]
    
    teams_df = load_teams_and_players(roster_years)
    
    print(f"Fetching historical NFL data for seasons: {historical_years}...")
    
    historical_weekly = nfl.import_weekly_data(historical_years)
    historical_schedules = nfl.import_schedules(historical_years)
    historical_pbp = nfl.import_pbp_data(historical_years)
    process_and_load_data(historical_weekly, historical_schedules, historical_pbp, teams_df)

    # --- Fetch and Load Current Season Data (2025-26 season via direct URLs) ---
    print(f"\nFetching live data for the current {NFL_CURRENT_SEASON} season...")
    try:
        current_pbp_url = f"https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{NFL_CURRENT_SEASON}.parquet"
        current_weekly_url = f"https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{NFL_CURRENT_SEASON}.parquet"
        current_games_url = f"https://github.com/nflverse/nfldata/raw/master/data/games.csv"

        current_pbp = pd.read_parquet(current_pbp_url)
        current_weekly = pd.read_parquet(current_weekly_url)
        current_schedules = pd.read_csv(current_games_url)
        current_schedules = current_schedules[current_schedules['season'] == NFL_CURRENT_SEASON]
        
        if current_weekly.empty:
            print("No data available yet for the current season.")
        else:
            print("Processing and loading current season data...")
            process_and_load_data(current_weekly, current_schedules, current_pbp, teams_df, is_update=True)

    except Exception as e:
        # Distinguish "no data yet" from a genuine processing bug - the old
        # message blamed the calendar for what was actually a schema mismatch.
        import traceback
        print(f"\n Current-season ({NFL_CURRENT_SEASON}) load failed: {type(e).__name__}: {e}")
        print(" Historical seasons are already loaded; only live data is missing.")
        traceback.print_exc()

    print("\n--- Football Data Seed Finished ---\n")

def seed_database(sports=("football", "basketball")):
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
                seed_football()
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
    seed_football()


        