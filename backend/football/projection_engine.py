# Core logic for calculating NFL player projections
#
# Mirrors the structure of basketball/projection_engine.py: recency-weighted
# baseline, context applied as shrunk deltas rather than blended levels, and
# probabilities from a skewed distribution instead of a raw hit count.
#
# The constants are NOT copied from the NBA engine. NFL has ~17 games a season
# instead of 82, different variance, and most opponents recur only every few
# years, so sd_inflation and the shrinkage terms have to be fitted separately -
# see analysis/backtest.py --league nfl.

import statistics
from dataclasses import dataclass

from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from football.models import NFLPlayer, NFLGame, NFLPlayerGameStats, NFLTeam
from football.schemas import NFLPlayerProjectionResponse, NFLPlayerAnalysis
from core.projection_math import (
    as_likelihood,
    decayed_mean,
    dispersion,
    hit_probability,
    shrunk_delta,
)

# --- Player Valid Stats ---
NFL_VALID_PLAYER_STATS = {
    "PASSING_YARDS": "passing_yards",
    "PASSING_TDS": "passing_tds",
    "INTERCEPTIONS": "interceptions",
    "PASS_ATTEMPTS": "pass_attempts",
    "PASS_COMPLETIONS": "pass_completions",
    "LONGEST_PASS": "longest_pass",
    "RUSHING_YARDS": "rushing_yards",
    "RUSHING_TDS": "rushing_tds",
    "RUSHING_ATTEMPTS": "rushing_attempts",
    "LONGEST_RUSH": "longest_rush",
    "RECEPTIONS": "receptions",
    "RECEIVING_YARDS": "receiving_yards",
    "RECEIVING_TDS": "receiving_tds",
    "LONGEST_RECEPTION": "longest_reception",
    "FUMBLES_LOST": "fumbles_lost",
}


@dataclass(frozen=True)
class NFLProjectionConfig:
    recent_games: int = 10          # ~half a season
    opponent_games: int = 4
    half_life: float = 4.0
    k_opponent: float = 6.0
    k_location: float = 4.0
    w_opponent: float = 0.60
    w_location: float = 0.50
    skewed_probability: bool = True
    # Fitted on NFL data, NOT copied from the NBA engine (which uses 1.20).
    # All three stats agreed independently on 1.35, each with a smooth minimum:
    #   receiving yards  3.90 / 3.77 / 3.50 / 3.93  (inflation 1.10-1.50)
    #   passing yards    3.94 / 3.35 / 2.87 / 4.09
    #   rushing yards    5.10 / 4.43 / 3.74 / 4.00
    # NFL needing more widening than NBA matches a 17-game season with higher
    # per-game variance.
    sd_inflation: float = 1.35


DEFAULT_CONFIG = NFLProjectionConfig()


def _fetch_recent(db: Session, player_id: str, limit: int, as_of=None):
    q = (
        db.query(NFLPlayerGameStats)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .filter(NFLPlayerGameStats.player_id == player_id)
    )
    if as_of is not None:
        q = q.filter(NFLGame.game_date < as_of)
    return q.order_by(desc(NFLGame.game_date)).limit(limit).all()


def _fetch_vs_opponent(db: Session, player_id: str, opponent_abbr: str, player_abbr: str,
                       limit: int, as_of=None):
    q = (
        db.query(NFLPlayerGameStats)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .filter(
            NFLPlayerGameStats.player_id == player_id,
            or_(NFLGame.home_team_abbr == opponent_abbr, NFLGame.away_team_abbr == opponent_abbr),
        )
    )
    # Exclude games the player played FOR that team, which would otherwise
    # match every one of his games from that spell.
    if player_abbr and player_abbr == opponent_abbr:
        return []
    if as_of is not None:
        q = q.filter(NFLGame.game_date < as_of)
    return q.order_by(desc(NFLGame.game_date)).limit(limit).all()


def project_nfl_player_stat(db: Session, player_id: str, opponent_team_id: int, stat_col: str,
                            is_home: bool, as_of=None, config: NFLProjectionConfig = DEFAULT_CONFIG):
    recent = _fetch_recent(db, player_id, config.recent_games, as_of)
    if not recent:
        return None

    opponent_abbr = db.query(NFLTeam.team_abbr).filter(NFLTeam.id == opponent_team_id).scalar()
    if not opponent_abbr:
        return None

    # Prefer the team recorded on each stat row; fall back to the player's
    # current team only for rows seeded before team_abbr existed.
    current_abbr = db.query(NFLPlayer.team_abbr).filter(NFLPlayer.id == player_id).scalar()
    team_for = lambda s: getattr(s, "team_abbr", None) or current_abbr
    player_abbr = current_abbr

    get = lambda s: getattr(s, stat_col, 0) or 0
    recent_values = [get(s) for s in recent]
    baseline = decayed_mean(recent_values, config.half_life)
    if baseline is None:
        return None

    vs_opponent = _fetch_vs_opponent(
        db, player_id, opponent_abbr, player_abbr, config.opponent_games, as_of
    )
    opp_values = [get(s) for s in vs_opponent]

    # Home/away resolved per game from the team the player was actually on,
    # so a trade no longer misattributes his history.
    location_values = [
        get(s) for s in recent
        if s.game and (
            (s.game.home_team_abbr == team_for(s)) if is_home
            else (s.game.away_team_abbr == team_for(s))
        )
    ]

    opponent_delta = shrunk_delta(opp_values, baseline, config.k_opponent, config.half_life)
    location_delta = shrunk_delta(location_values, baseline, config.k_location, config.half_life)

    projected = max(0.0, baseline + config.w_opponent * opponent_delta + config.w_location * location_delta)
    sd = dispersion(recent_values, fallback_mean=projected) * config.sd_inflation

    home_values = [get(s) for s in recent if s.game and s.game.home_team_abbr == team_for(s)]
    away_values = [get(s) for s in recent if s.game and s.game.away_team_abbr == team_for(s)]

    return {
        "projected": projected,
        "sd": sd,
        "recent_values": recent_values,
        "recent_avg": round(statistics.mean(recent_values), 1) if recent_values else 0.0,
        "vs_opponent_avg": round(statistics.mean(opp_values), 1) if opp_values else "N/A",
        "home_avg": round(statistics.mean(home_values), 1) if home_values else (
            round(statistics.mean(recent_values), 1) if recent_values else 0.0),
        "away_avg": round(statistics.mean(away_values), 1) if away_values else (
            round(statistics.mean(recent_values), 1) if recent_values else 0.0),
        "games_in_pool": len(recent) + len(vs_opponent),
    }


def get_nfl_player_projection(db: Session, player_id: str, opponent_team_id: int, prop_type: str,
                              is_home: bool = True, line: float = None, direction: str = None,
                              as_of=None, config: NFLProjectionConfig = DEFAULT_CONFIG):
    stat_col = NFL_VALID_PLAYER_STATS.get((prop_type or "").upper())
    if not stat_col:
        return {"error": f"Invalid prop_type '{prop_type}'."}

    result = project_nfl_player_stat(
        db, player_id, opponent_team_id, stat_col, is_home, as_of=as_of, config=config
    )
    if result is None:
        return {"error": f"No recent game data for player {player_id}"}

    projected, sd = result["projected"], result["sd"]

    likelihood = None
    if line is not None and direction is not None:
        # Previously this counted how many of the last 10 games cleared the
        # line, which ignored the projection entirely and quantised to 10%.
        likelihood = as_likelihood(
            hit_probability(projected, sd, float(line), direction, skewed=config.skewed_probability)
        )

    return NFLPlayerProjectionResponse(
        projected_stat=round(projected, 1),
        upper_bound=round(projected + sd, 1),
        lower_bound=round(max(0, projected - sd), 1),
        likelihood=likelihood,
        analysis=NFLPlayerAnalysis(
            recent_avg=result["recent_avg"],
            vs_opponent_avg=result["vs_opponent_avg"],
            home_avg=result["home_avg"],
            away_avg=result["away_avg"],
            games_in_pool=result["games_in_pool"],
        ),
    )
