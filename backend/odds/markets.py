"""
Our market keys <-> The Odds API player-prop market keys, per league.

Free tier = 500 credits a month, and an event-odds call costs
[markets returned] x [regions]. So the DEFAULT set is the four props people
bet most, from one region (DFS: PrizePicks, Underdog, Pick6, Dabble). More
markets or the sportsbook region are an env change (ODDS_MARKETS /
ODDS_REGIONS) once the plan allows it.
"""
ODDS_MARKETS = {
    "nfl": {
        "PASSING_YARDS": "player_pass_yds",
        "RUSHING_YARDS": "player_rush_yds",
        "RECEIVING_YARDS": "player_reception_yds",
        "RECEPTIONS": "player_receptions",
        "PASSING_TDS": "player_pass_tds",
        "PASS_COMPLETIONS": "player_pass_completions",
        "PASS_ATTEMPTS": "player_pass_attempts",
        "RUSHING_ATTEMPTS": "player_rush_attempts",
        "INTERCEPTIONS": "player_pass_interceptions",
        "LONGEST_RECEPTION": "player_reception_longest",
        "ANYTIME_TD": "player_tds_over",
        "RUSH_REC_YARDS": "player_rush_reception_yds",
        "PASS_RUSH_YARDS": "player_pass_rush_yds",
    },
    "nba": {
        "pts": "player_points",
        "reb": "player_rebounds",
        "ast": "player_assists",
        "3pm": "player_threes",
        "blk": "player_blocks",
        "stl": "player_steals",
        "pra": "player_points_rebounds_assists",
        "pr": "player_points_rebounds",
        "pa": "player_points_assists",
        "ra": "player_rebounds_assists",
        "stocks": "player_blocks_steals",
        "tov": "player_turnovers",
        "fgm": "player_field_goals",
        "ftm": "player_frees_made",
        "fta": "player_frees_attempted",
        "fantasy": "player_fantasy_points",      # DFS apps only
    },
    # Keys are OUR market keys (gamelines/props.py MARKETS).
    # CFB uses the NFL's market names on The Odds API. Not in DEFAULT_MARKETS
    # yet: adding them spends credits, so check the budget first.
    "cfb": {
        "PASSING_YARDS": "player_pass_yds",
        "RUSHING_YARDS": "player_rush_yds",
        "RECEIVING_YARDS": "player_reception_yds",
        "RECEPTIONS": "player_receptions",
        "PASSING_TDS": "player_pass_tds",
        "PASS_COMPLETIONS": "player_pass_completions",
        "PASS_ATTEMPTS": "player_pass_attempts",
        "RUSHING_ATTEMPTS": "player_rush_attempts",
        "RUSH_REC_YARDS": "player_rush_reception_yds",
        "PASS_RUSH_YARDS": "player_pass_rush_yds",
    },
    # Soccer (every competition): mapped, not fetched by default (credit budget).
    **{lg: {"GOALS": "player_goal_scorer_anytime", "SHOTS_ON_TARGET": "player_shots_on_target",
            "SHOTS": "player_shots", "ASSISTS": "player_assists"}
       for lg in ("epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")},
    "wnba": {
        "POINTS": "player_points",
        "REBOUNDS": "player_rebounds",
        "ASSISTS": "player_assists",
        "THREES": "player_threes",
        "PRA": "player_points_rebounds_assists",
        "STEALS": "player_steals",
        "BLOCKS": "player_blocks",
    },
    "nhl": {
        "POINTS": "player_points",
        "GOALS": "player_goals",
        "ASSISTS": "player_assists",
        "SHOTS_ON_GOAL": "player_shots_on_goal",
        "BLOCKED_SHOTS": "player_blocked_shots",
        "SAVES": "player_total_saves",
        "POWER_PLAY_POINTS": "player_power_play_points",
        "FACEOFFS_WON": "player_faceoffs_won",
        "TIME_ON_ICE": "player_time_on_ice",
    },
    "mlb": {
        "HITS": "batter_hits",
        "TOTAL_BASES": "batter_total_bases",
        "HOME_RUNS": "batter_home_runs",
        "RBIS": "batter_rbis",
        "RUNS": "batter_runs_scored",
        "HITS_RUNS_RBIS": "batter_hits_runs_rbis",
        "STOLEN_BASES": "batter_stolen_bases",
        "BATTER_WALKS": "batter_walks",
        "BATTER_STRIKEOUTS": "batter_strikeouts",
        "PITCHER_STRIKEOUTS": "pitcher_strikeouts",
        "PITCHER_OUTS": "pitcher_outs",
        "EARNED_RUNS": "pitcher_earned_runs",
        "HITS_ALLOWED": "pitcher_hits_allowed",
        "WALKS_ALLOWED": "pitcher_walks",
        "SINGLES": "batter_singles",
        "DOUBLES": "batter_doubles",
        "HITTER_FANTASY": "batter_fantasy_score",
    },
}

DEFAULT_MARKETS = {
    # Oct 2026: the most-played DFS markets per sport. Budget for the 20K plan
    # is in .github/workflows/odds-refresh.yml - re-check it before adding more.
    "nfl": ("PASSING_YARDS", "RUSHING_YARDS", "RECEIVING_YARDS", "RECEPTIONS",
            "PASSING_TDS", "RUSH_REC_YARDS", "PASS_RUSH_YARDS"),
    # Fantasy score is DFS-only and among the most-played NBA props there.
    "nba": ("pts", "reb", "ast", "3pm", "fantasy", "pra", "pr", "pa", "ra"),
    "wnba": ("POINTS", "REBOUNDS", "ASSISTS", "THREES"),
    "nhl": ("POINTS", "SHOTS_ON_GOAL", "ASSISTS", "SAVES"),
    # Hitter fantasy and pitcher outs added during the World Series (few games).
    # In spring, with ~13 games a day, MLB's six markets need a budget check.
    "mlb": ("HITS", "TOTAL_BASES", "HITS_RUNS_RBIS", "PITCHER_STRIKEOUTS", "HITTER_FANTASY", "PITCHER_OUTS"),
    # Dec 2026 (Daniel: "ready to fetch them"). CFB: the four most-played; bowl
    # season is ~40 games. Soccer: shots and shots on target are what the DFS
    # apps post; goals come as the anytime-scorer Yes/No (= over 0.5).
    "cfb": ("PASSING_YARDS", "RUSHING_YARDS", "RECEIVING_YARDS", "RECEPTIONS"),
    **{lg: ("SHOTS", "SHOTS_ON_TARGET", "GOALS", "ASSISTS")
       for lg in ("epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")},
}

# How far ahead to fetch props, per league. Daily sports post props a day or
# two before tip-off, so fetching their whole week spends credits on games
# whose markets come back later anyway; NFL keeps the full week (its lines go
# up early and people bet midweek). Override the daily-sport cap with
# ODDS_DAILY_SPORT_HOURS. See the credit budget in .github/workflows/odds-refresh.yml.
# CFB and soccer too (Dec 2026): their props go up a day or two out, and a
# 72-hour cap keeps them to ~3 fetches a game instead of ~7.
DAILY_SPORTS = ("nba", "wnba", "nhl", "mlb", "cfb", "epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")
DAILY_SPORT_HOURS = 72


def horizon_hours(league: str, hours: int) -> int:
    """The fetch window for this league: the run's window, capped for daily sports."""
    import os
    cap = int(os.getenv("ODDS_DAILY_SPORT_HOURS", DAILY_SPORT_HOURS))
    return min(hours, cap) if league in DAILY_SPORTS else hours


# Which book's number is "the" line when several are posted: the DFS apps
# users told us they compare against first, then the big sportsbooks.
BOOK_PREFERENCE = ("prizepicks", "underdog", "pick6", "dabble_us_dfs",
                   "draftkings", "fanduel", "betmgm", "williamhill_us")

BOOK_NAMES = {
    "prizepicks": "PrizePicks", "underdog": "Underdog", "pick6": "DK Pick6",
    "dabble_us_dfs": "Dabble", "draftkings": "DraftKings", "fanduel": "FanDuel",
    "betmgm": "BetMGM", "williamhill_us": "Caesars", "betrivers": "BetRivers",
    "fanatics": "Fanatics", "espnbet": "theScore Bet",
}

def _odds_sports():
    """league -> The Odds API sport key, from the league registry (core/leagues.py)."""
    from core import leagues
    return {lg.id: lg.odds_key for lg in leagues.LEAGUES.values() if lg.odds_key}


ODDS_SPORT = _odds_sports()


def ours_for(league: str, odds_key: str):
    for ours, theirs in ODDS_MARKETS.get(league, {}).items():
        if theirs == odds_key:
            return ours
    return None
