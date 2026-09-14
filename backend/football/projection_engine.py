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
    combine_weights,
    decayed_mean,
    decayed_weights,
    dispersion,
    hit_probability,
    shrunk_delta,
    team_weights,
    usage_weights,
    weighted_mean,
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

    # --- Player movement / role change ------------------------------------
    #
    # Fitted on 814 held-out NFL player-games RESTRICTED to players who changed
    # team or workload (analysis/backtest.py --role-sweep --only-moved). Over
    # the full population these are no-ops, so measuring there would have
    # averaged the effect away.
    #
    #                            MAE     dMAE      P     calErr
    #   no role adjustment      13.48       -       -      5.44
    #   team discount 0.40      13.41   -0.061   0.97      5.43   <- chosen
    #   team discount 0.20      13.39   -0.089   0.96      5.45
    #   exclude old team        13.35   -0.121   0.93      5.72
    #   usage only (0.60)       13.41   -0.064   0.88      5.60
    #   usage only (1.00)       13.35   -0.125   1.00      5.73
    #   both (0.40 + 0.60)      13.38   -0.098   0.93      5.84
    #
    # Two findings drove the settings below.
    #
    # 1. The team discount is a small but real gain and the ONLY variant that
    #    doesn't damage calibration. 0.20 and 0.40 are indistinguishable
    #    (dMAE differs by 0.03 with calErr differing by 0.02); 0.40 is the more
    #    conservative of the two. Excluding old-team games outright scored the
    #    best raw MAE but wasn't significant and cost 0.3 of calibration - the
    #    two-game-sample problem showing up as predicted.
    #
    # 2. USAGE WEIGHTING IS OFF FOR NFL. It improves MAE (significantly, at
    #    scale 1.00) while making calibration worse in every variant - 5.44 up
    #    to 5.73, and 6.17 when aggressive. Accuracy here is already ~1.15 above
    #    an irreducible noise floor of 12.20, so a 0.13-yard MAE gain is not
    #    worth a third of a calibration point when the whole point of the
    #    projection is the probability attached to a line. It stays implemented
    #    and switchable because the sweep only tested receiving yards.
    #
    # NBA reaches the opposite conclusion on both parameters - see
    # basketball/projection_engine.py. They are fitted separately for the same
    # reason sd_inflation is.
    team_change_discount: float = 0.40
    # None disables usage weighting. When set, it's the relative gap at which a
    # game's weight decays by 1/e: 0.6 means a game at half (or 1.5x) the
    # current snap count keeps e^-1 of its weight.
    usage_scale: float | None = None
    # How many of the most recent games define "current" workload. Short on
    # purpose - a role change is exactly the case where the old average is
    # wrong, so the reference must react faster than the baseline does.
    usage_reference_games: int = 3
    # Floor so a single unusual game is discounted, never erased.
    usage_floor: float = 0.25


DEFAULT_CONFIG = NFLProjectionConfig()

# A configuration with both movement adjustments off, for A/B in the backtest.
NO_ROLE_CONFIG = NFLProjectionConfig(team_change_discount=1.0, usage_scale=None)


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

    # --- Player movement and role change ----------------------------------
    #
    # `recent` is most-recent-first, so recent[0] is the player's latest game -
    # the best available statement of who he plays for and how much he plays
    # NOW. Both adjustments below are measured against that, not against the
    # season-long average, because a role change is precisely the case where
    # the season-long average is the thing that's wrong.
    #
    # Worked example. A tight end who was second string for four seasons signs
    # elsewhere and starts. Without this, his baseline is dominated by years of
    # 20-snap games and the projection lands near his backup output no matter
    # how he has played since moving. With it, the old team's games are
    # discounted AND the low-snap games fade, so the handful of starter-workload
    # games carry the projection.
    latest_team = next((getattr(s, "team_abbr", None) for s in recent
                        if getattr(s, "team_abbr", None)), None) or current_abbr
    same_team_flags = [
        None if getattr(s, "team_abbr", None) is None
        else (getattr(s, "team_abbr") == latest_team)
        for s in recent
    ]

    snaps = [getattr(s, "offense_snaps", None) for s in recent]
    recent_snaps = [u for u in snaps[: config.usage_reference_games] if u]
    usage_reference = statistics.mean(recent_snaps) if recent_snaps else None
    pool_snaps = [u for u in snaps if u]
    # >1 means the player is playing more now than over the window as a whole.
    usage_shift = (
        usage_reference / statistics.mean(pool_snaps)
        if usage_reference and pool_snaps else None
    )

    weights = combine_weights(
        decayed_weights(len(recent), config.half_life),
        team_weights(same_team_flags, config.team_change_discount),
        usage_weights(snaps, usage_reference, config.usage_scale, config.usage_floor),
    )

    baseline = weighted_mean(recent_values, weights)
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
        # Surfaced so the backtest can slice on "did this player actually move
        # or change role", which is the only population these adjustments can
        # affect. Averaged over everyone they are diluted to nothing.
        "team_changed": any(flag is False for flag in same_team_flags),
        "usage_reference": usage_reference,
        "usage_shift": usage_shift,
        "games_with_current_team": sum(1 for f in same_team_flags if f is not False),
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
