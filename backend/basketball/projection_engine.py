# basketball/projection_engine.py
#
# NBA player prop projections.
#
# Modelling notes:
#   - Counting stats are projected as (per-minute rate x projected minutes)
#     rather than as raw game totals. Points, rebounds etc. are close to
#     linear in playing time, so a foul-trouble or blowout game badly drags a
#     raw average even though the player's underlying rate was unchanged.
#   - Recent form is recency-weighted, not a flat mean.
#   - Opponent and home/away effects are applied as shrunk *adjustments* to a
#     baseline, not blended as separate levels (which double-counted, since
#     the recent window already contains those games).
#   - `as_of` lets the backtester project a historical game using only data
#     available before it. Without it any evaluation leaks future results.

import statistics
from dataclasses import dataclass

from sqlalchemy.orm import Session, contains_eager
from sqlalchemy import desc, or_

from basketball.models import Player, Team, Game, PlayerGameStats
from core.projection_math import (
    as_likelihood,
    probability_ladder,
    combine_weights,
    decayed_mean,
    decayed_weights,
    defense_factor,
    dispersion,
    hit_probability,
    robust_decayed_mean,
    shrunk_delta,
    team_weights,
    usage_weights,
    weighted_mean,
)
from core import defense
from core import consistency
from core.breakdown import Waterfall
from core.request_cache import session_memo

VALID_STATS = {
    'pts': 'points',
    'reb': 'rebounds',
    'ast': 'assists',
    'stl': 'steals',
    'blk': 'blocks',
    'fgm': 'field_goals_made',
    'fga': 'field_goals_attempted',
    '3pm': 'three_pointers_made',
    '3pa': 'three_pointers_attempted',
    'ftm': 'free_throws_made',
    'fta': 'free_throws_attempted',
    'tov': 'turnovers',
}

# Every NBA counting stat here scales with minutes played.
MINUTE_SCALED = set(VALID_STATS.values())

# Combo markets books and DFS apps post. Each component is projected through
# the full engine (own recency, opponent, minutes), summed, and its sd
# combined with a common correlation; the last-N strip is summed PER GAME.
# {column: weight}. Plain combos weigh each stat 1.
COMPOSITE_STATS = {
    "pra": {"points": 1, "rebounds": 1, "assists": 1},
    "pr": {"points": 1, "rebounds": 1},
    "pa": {"points": 1, "assists": 1},
    "ra": {"rebounds": 1, "assists": 1},
    "stocks": {"steals": 1, "blocks": 1},
    # NBA fantasy score as the DFS apps post it: points 1, rebound 1.2,
    # assist 1.5, steal 3, block 3, turnover -1.
    "fantasy": {"points": 1, "rebounds": 1.2, "assists": 1.5, "steals": 3, "blocks": 3, "turnovers": -1},
}


def stat_value(row, key):
    """The settled value of market `key` from one box-score row (None = unknown market)."""
    key = (key or "").lower()
    if key in COMPOSITE_STATS:
        return float(sum(w * (getattr(row, c) or 0) for c, w in COMPOSITE_STATS[key].items()))
    col = VALID_STATS.get(key)
    return float(getattr(row, col) or 0) if col else None
# Assumed, not fitted: a player's lines move together with his minutes, but
# not perfectly. Stated plainly, as for the NFL composites.
COMPOSITE_CORRELATION = 0.3


@dataclass(frozen=True)
class ProjectionConfig:
    """Tunable parameters. Exposed as a dataclass so the backtester can sweep
    them instead of them being magic numbers buried in the formula."""
    recent_games: int = 15
    opponent_games: int = 6
    half_life: float = 5.0          # games; smaller = more reactive to form
    k_opponent: float = 6.0         # shrinkage constant for vs-opponent
    k_location: float = 5.0         # shrinkage constant for home/away
    w_opponent: float = 0.60        # how much of the shrunk delta to apply
    w_location: float = 0.50
    # Backtesting turned this OFF. The theory was that low-minute games are
    # anomalies (foul trouble, blowouts) worth trimming, but on real data they
    # recur often enough that trimming over-projects: MAE 4.85 -> 4.92 and
    # bias +0.25 -> +0.38 on 400 held-out player-games. Kept as a switch so
    # the sweep can re-test it on other stats.
    use_minute_rates: bool = False
    trim_low_minutes: int = 1
    # Counting stats are right-skewed; a symmetric normal overstates P(over).
    skewed_probability: bool = True
    # sd is estimated from a short window and ignores uncertainty in the mean
    # itself, so the predictive distribution is too narrow - backtesting showed
    # stated 95% outcomes landing 88% of the time.
    #
    # 1.20 chosen by sweep on 400 held-out player-games: calibration error
    # 3.75 / 2.62 / 3.21 at inflation 1.10 / 1.20 / 1.35. The smooth minimum
    # (rather than a single lucky value) is what makes this trustworthy.
    # Accuracy is unaffected - this only changes the spread, not the centre.
    sd_inflation: float = 1.20

    # --- Player movement / role change ------------------------------------
    #
    # Minutes stand in for snaps; basketball_player_game_stats already records
    # team_id per game, so a trade is visible without any new ingestion.
    #
    # Fitted on 656 held-out player-games restricted to players who changed
    # team or workload (--role-sweep --only-moved). The NFL engine reaches the
    # OPPOSITE conclusion on both parameters, which is why they're fitted
    # separately rather than shared:
    #
    #                            MAE     dMAE      P     calErr
    #   no role adjustment       5.26       -       -     13.58
    #   team discount 0.40       5.25   -0.002   0.66     13.42
    #   team discount 0.20       5.25   -0.003   0.63     13.35
    #   exclude old team         5.25   -0.005   0.64     13.31
    #   usage only (0.60)        5.20   -0.062   1.00     13.04
    #   usage only (0.35)        5.19   -0.066   1.00     12.60   <- chosen
    #   both (0.40 + 0.60)       5.20   -0.061   1.00     13.07
    #
    # 1. TEAM DISCOUNT IS OFF FOR NBA. Every variant of it is indistinguishable
    #    from doing nothing (dMAE 0.005 at best, P around 0.65). That fits the
    #    sport: an 82-game season means a traded player accumulates a new-team
    #    sample within weeks, and the recency decay already handles it. A
    #    parameter that demonstrably does nothing is worse than no parameter.
    #
    # 2. Usage weighting is a real gain here - significant at P=1.00, and it
    #    improves calibration rather than costing it (13.58 -> 12.60). The
    #    tighter scale wins, i.e. minutes have to match more closely before a
    #    game counts in full.
    #
    # Worth knowing: on this subset the projection carries a bias of -2.26
    # points, meaning players whose role changed systematically OUTPERFORM it.
    # These settings shave 0.07 off MAE and leave that bias almost untouched.
    # The structure is still there; this does not capture it.
    team_change_discount: float = 1.0
    usage_scale: float | None = 0.35
    usage_reference_games: int = 3
    usage_floor: float = 0.25

    # --- Opposing defence -------------------------------------------------
    #
    # Fitted on 2,957 held-out player-games (--defense-sweep, full population -
    # every game has an opponent, so there is no sub-slice to isolate):
    #
    #                            MAE     dMAE      P     calErr
    #   no defence adjustment    5.12       -       -      3.83
    #   w=0.25                   5.10   -0.017   1.00      3.90   <- chosen
    #   w=0.50                   5.09   -0.030   1.00      4.04
    #   w=0.75                   5.08   -0.041   1.00      4.36
    #   w=1.00                   5.07   -0.049   1.00      4.60
    #   w=0.50, k=8              5.09   -0.025   1.00      4.00
    #   defence, no vs-opponent  5.13   +0.008   0.34      4.04
    #
    # Every weight is a genuine improvement - P=1.00 across the board, which is
    # more than the role or decay work managed. But accuracy and calibration
    # pull in opposite directions: each step up in weight buys about 0.012 of
    # MAE and costs 0.15-0.25 of calibration.
    #
    # 0.25 is chosen because the model is already only 0.43 above an
    # irreducible noise floor of 4.64, so there is almost no accuracy left to
    # win, while calibration is what a betting line is actually judged on.
    # w=1.00 buys 0.6% of MAE for 20% worse calibration - the wrong trade here.
    #
    # The last row also settles a question worth asking: replacing the
    # vs-opponent term with this one is NOISE (P=0.34), so the NBA's
    # "player's history against this team" signal is doing real work and stays.
    # NFL may differ - see the note in football/projection_engine.py.
    #
    # Window length and shrinkage barely matter (6 vs 20 games: 0.005 of MAE),
    # so the defaults are left at the middle of the range.
    defense_games: int = 10
    k_defense: float = 4.0
    w_defense: float = 0.25
    defense_clip_low: float = 0.80
    defense_clip_high: float = 1.25

    # --- Teammates out (item 27b; basketball/absence.py, core/absence.py) --
    # 0 = off. 1 = the fitted pooled redistribution of absent teammates'
    # minutes (coefficients in core/absence_coeffs.json, identity until
    # fitted). Stays 0 until analysis/absence_fit.py and the backtest's
    # --redistribution-sweep --only-teammate-out show it helps on held-out games.
    #
    # MEASURED 3 Nov 2026 (every absence counted; alpha same 0.064, everyone
    # 0.186; 1,300 teammate-out player-games, absences from box scores):
    #   PTS  x0.5 dMAE +0.13, x1.0 +0.33; bias +0.53 -> +1.19 / +1.84  P=0.00
    #   REB  x0.5 +0.02,  x1.0 +0.06; AST x0.5 +0.03, x1.0 +0.08     P=0.00
    #   calibration worse everywhere. NOT shipped. The engine was already
    #   +0.5 high on this slice: ongoing absences are in recent form, so the
    #   boost double-counts. absence_fresh_only (new absences only) is the
    #   follow-up being measured.
    w_absence: float = 0.0
    absence_fresh_only: bool = True
    # Look up absences even when not applying them, so the backtest can score
    # every config on the same teammate-out games. Off live.
    track_absence: bool = False


DEFAULT_CONFIG = ProjectionConfig()

# Both movement adjustments off, for A/B in the backtest.
NO_ROLE_CONFIG = ProjectionConfig(team_change_discount=1.0, usage_scale=None)


def _played(stat):
    return (stat.minutes_played or 0) > 0


@session_memo
def _team_abbreviations(db: Session):
    return dict(db.query(Team.id, Team.abbreviation).all())


# Memoised per session (core/request_cache.py): Top Picks projects ~11 markets
# per player, and composites re-project their parts, so these two reads ran
# ~2,450 times each for one NBA slate (5,283 queries, 18 s cold in production).
@session_memo
def _fetch_recent(db: Session, player_id: int, limit: int, as_of=None):
    # contains_eager: the rows' games are read for the per-game list in the
    # response; without it that's one lazy SELECT per game.
    q = (
        db.query(PlayerGameStats)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .options(contains_eager(PlayerGameStats.game))
        .filter(PlayerGameStats.player_id == player_id, PlayerGameStats.minutes_played > 0)
    )
    if as_of is not None:
        q = q.filter(Game.game_date < as_of)
    return q.order_by(desc(Game.game_date)).limit(limit).all()


@session_memo
def _fetch_vs_opponent(db: Session, player_id: int, opponent_team_id: int, limit: int, as_of=None):
    q = (
        db.query(PlayerGameStats)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(
            PlayerGameStats.player_id == player_id,
            PlayerGameStats.minutes_played > 0,
            # Exclude games where the player's own team is the "opponent",
            # which happens if the UI lets you pick the player's own team.
            PlayerGameStats.team_id != opponent_team_id,
            or_(Game.home_team_id == opponent_team_id, Game.away_team_id == opponent_team_id),
        )
    )
    if as_of is not None:
        q = q.filter(Game.game_date < as_of)
    return q.order_by(desc(Game.game_date)).limit(limit).all()


def _defense_multiplier(db: Session, opponent_team_id: int, stat_col: str, as_of,
                        config: "ProjectionConfig") -> float:
    """
    Scale factor for the defence being faced, as (factor, n_samples).

    n_samples separates "average defence" from "no data" - both give 1.0, and
    only the second is a bug.
    """
    if not config.w_defense:
        return 1.0, 0

    column = defense.NBA_DEFENSE_COLUMN.get(stat_col)
    if column is None:
        return 1.0, 0

    allowed = [v for v in defense.nba_allowed(
        db, opponent_team_id, column, config.defense_games, as_of) if v is not None]
    league = defense.nba_league_average(db, column, as_of)
    factor = defense_factor(
        allowed, league,
        k=config.k_defense,
        weight=config.w_defense,
        half_life=config.half_life,
        clip=(config.defense_clip_low, config.defense_clip_high),
    )
    return factor, len(allowed)


def project_player_stat(
    db: Session,
    player_id: int,
    opponent_team_id: int,
    stat_col: str,
    is_home: bool,
    as_of=None,
    config: ProjectionConfig = DEFAULT_CONFIG,
):
    """Core projection. Returns a dict or None when there's no usable history."""
    recent = _fetch_recent(db, player_id, config.recent_games, as_of)
    if not recent:
        return None

    get = lambda s: getattr(s, stat_col, 0) or 0
    minutes = [s.minutes_played or 0 for s in recent]
    raw_values = [get(s) for s in recent]

    use_rates = config.use_minute_rates and stat_col in MINUTE_SCALED
    projected_minutes = robust_decayed_mean(
        minutes, config.half_life, trim_low=config.trim_low_minutes
    ) or 0.0

    if use_rates and projected_minutes > 0:
        # Work in per-minute space, then scale back up by expected minutes.
        series = [get(s) / s.minutes_played for s in recent if s.minutes_played]
        scale = projected_minutes
    else:
        series = raw_values
        scale = 1.0

    # --- Player movement and role change ----------------------------------
    # `recent` is most-recent-first, so recent[0] describes the player's team
    # and workload NOW. Games for a previous team are discounted, and games at
    # a very different minutes load fade out - which is a soft version of
    # "last N games in the current role". See core/projection_math.py.
    latest_team = next((s.team_id for s in recent if s.team_id is not None), None)
    same_team_flags = [
        None if s.team_id is None else (s.team_id == latest_team) for s in recent
    ]
    recent_minutes = [m for m in minutes[: config.usage_reference_games] if m]
    usage_reference = statistics.mean(recent_minutes) if recent_minutes else None
    pool_minutes = [m for m in minutes if m]
    usage_shift = (
        usage_reference / statistics.mean(pool_minutes)
        if usage_reference and pool_minutes else None
    )

    weights = combine_weights(
        decayed_weights(len(series), config.half_life),
        team_weights(same_team_flags[: len(series)], config.team_change_discount),
        usage_weights(minutes[: len(series)], usage_reference,
                      config.usage_scale, config.usage_floor),
    )

    baseline = weighted_mean(series, weights)
    if baseline is None:
        return None

    # "How we got here" (core/breakdown.py), in stat units. With minute rates
    # on, the engine works per minute and scales at the end; each step here
    # is that same term times the projected minutes.
    wf = Waterfall(f"Last {len(raw_values)} games", statistics.mean(raw_values))
    role_note = None
    if any(flag is False for flag in same_team_flags):
        role_note = "earlier games for another team count less"
    elif use_rates and projected_minutes > 0:
        role_note = f"per minute, at {projected_minutes:.0f} projected minutes"
    wf.to("form", "Recent games weighted up", baseline * scale, note=role_note)

    def to_series(stats):
        if use_rates and projected_minutes > 0:
            return [get(s) / s.minutes_played for s in stats if s.minutes_played]
        return [get(s) for s in stats]

    vs_opponent = _fetch_vs_opponent(db, player_id, opponent_team_id, config.opponent_games, as_of)
    location_stats = [s for s in recent if bool(s.is_home) == bool(is_home)]

    opponent_delta = shrunk_delta(to_series(vs_opponent), baseline, config.k_opponent, config.half_life)
    location_delta = shrunk_delta(to_series(location_stats), baseline, config.k_location, config.half_life)

    opponent_abbr = _team_abbreviations(db).get(opponent_team_id, "opponent")
    wf.to("opponent", f"History vs {opponent_abbr}",
          (baseline + config.w_opponent * opponent_delta) * scale,
          note=f"{len(vs_opponent)} past meeting{'s' if len(vs_opponent) != 1 else ''}" if vs_opponent else None)
    projected_rate = baseline + config.w_opponent * opponent_delta + config.w_location * location_delta
    projected = wf.to("location", "Home games" if is_home else "Road games",
                      max(0.0, projected_rate * scale))

    # --- Opposing defence --------------------------------------------------
    # Multiplicative and applied last, for the same reason as the NFL engine:
    # it scales a level rather than shifting it. Distinct from opponent_delta
    # above, which is this player's own history against this team.
    defense_multiplier, defense_samples = _defense_multiplier(
        db, opponent_team_id, stat_col, as_of, config)
    projected = wf.to("defense", f"{opponent_abbr} defence", max(0.0, projected * defense_multiplier),
                      factor=defense_multiplier)

    # --- Teammates out (item 27b) ------------------------------------------
    # More minutes for whoever's left; per-minute production assumed steady
    # (v1 of the rate side is "no change"). Off unless w_absence > 0.
    absence_factor, absent, sd_mult = 1.0, [], 1.0
    if config.w_absence or config.track_absence:
        from basketball import absence as nba_absence
        from core import clock
        raw_factor, absent, raw_sd = nba_absence.boost(
            db, player_id, latest_team, as_of or clock.sports_today(), as_of,
            fresh_only=config.absence_fresh_only)
        absence_factor = 1 + config.w_absence * (raw_factor - 1)
        sd_mult = 1 + config.w_absence * (raw_sd - 1)
    if absent and absence_factor != 1.0:
        who = ", ".join(a["name"] for a in absent[:3])
        projected = wf.to("teammates", "Teammate out: more minutes expected", projected * absence_factor,
                          factor=absence_factor, note=f"{who} out")

    sd = dispersion(raw_values, fallback_mean=projected) * config.sd_inflation * sd_mult

    return {
        "projected": projected,
        "sd": sd,
        "raw_values": raw_values,
        "recent_avg": round(statistics.mean(raw_values), 1) if raw_values else 0.0,
        "vs_opponent_avg": (
            round(statistics.mean([get(s) for s in vs_opponent]), 1) if vs_opponent else "N/A"
        ),
        "home_avg": _split_avg(recent, get, True),
        "away_avg": _split_avg(recent, get, False),
        "projected_minutes": round(projected_minutes, 1),
        "games_in_pool": len(recent) + len(vs_opponent),
        "breakdown": wf.result(),
        "recent_games": _recent_games(db, recent, get),
        # For the backtest's moved-players slice - see the NFL engine.
        "team_changed": any(flag is False for flag in same_team_flags),
        "usage_reference": usage_reference,
        "usage_shift": usage_shift,
        "games_with_current_team": sum(1 for f in same_team_flags if f is not False),
        "defense_multiplier": round(defense_multiplier, 3),
        "defense_samples": defense_samples,
        # Absent teammates (always present when tracked, so the backtest can
        # slice on "a rotation teammate was out"); applied only with w_absence.
        "teammates_out": absent,
        "absence_factor": round(absence_factor, 3),
    }


def _recent_games(db, recent, get):
    abbr = _team_abbreviations(db)
    games = []
    for s in recent:
        g = s.game
        home = bool(s.is_home)
        opp_id = (g.away_team_id if home else g.home_team_id) if g else None
        games.append({
            "date": g.game_date.isoformat() if g and g.game_date else None,
            "opponent": abbr.get(opp_id),
            "is_home": home,
            "value": round(float(get(s)), 1),
        })
    return games


def _split_avg(stats, get, want_home):
    subset = [get(s) for s in stats if bool(s.is_home) == want_home]
    if subset:
        return round(statistics.mean(subset), 1)
    # Fall back to the overall average rather than 0.0 - the old code returned
    # 0.0 and multiplied it into the projection, silently deflating it.
    allv = [get(s) for s in stats]
    return round(statistics.mean(allv), 1) if allv else 0.0


def _project_composite(db, player_id, opponent_team_id, weights, is_home, as_of, config):
    """Weighted sum of the component projections ({column: weight})."""
    cols, ws = list(weights), list(weights.values())
    parts = [project_player_stat(db, player_id, opponent_team_id, c, is_home, as_of=as_of, config=config)
             for c in cols]
    if any(p is None for p in parts):
        return None
    # Var(sum w_i X_i) with a common correlation; a negative weight (turnovers
    # in fantasy score) correctly offsets rather than adds.
    sds = [w * p["sd"] for w, p in zip(ws, parts)]
    var = sum(x * x for x in sds)
    for i, a in enumerate(sds):
        for b in sds[i + 1:]:
            var += 2 * COMPOSITE_CORRELATION * a * b
    wsum = lambda key: round(sum(w * p[key] for w, p in zip(ws, parts)), 1)  # noqa: E731
    first = parts[0]
    # Strip: components come from the same game list, newest first - sum by
    # position (and date, to be safe).
    strip = []
    for games in zip(*(p.get("recent_games") or [] for p in parts)):
        if len({g.get("date") for g in games}) == 1:
            strip.append({**games[0], "value": round(sum(w * g["value"] for w, g in zip(ws, games)), 1)})
    return {
        "projected": sum(w * p["projected"] for w, p in zip(ws, parts)),
        "sd": max(var, 0.0) ** 0.5,
        "recent_avg": wsum("recent_avg"),
        "vs_opponent_avg": first["vs_opponent_avg"] if not all(isinstance(p["vs_opponent_avg"], (int, float)) for p in parts)
        else wsum("vs_opponent_avg"),
        "home_avg": wsum("home_avg"),
        "away_avg": wsum("away_avg"),
        "projected_minutes": first["projected_minutes"],
        "games_in_pool": first["games_in_pool"],
        "recent_games": strip,
    }


def get_player_projection(
    db: Session,
    player_id: int,
    opponent_team_id: int,
    prop_type: str,
    is_home: bool,
    line: float = None,
    direction: str = None,
    as_of=None,
    config: ProjectionConfig = DEFAULT_CONFIG,
):
    key = (prop_type or "").lower()
    if key in COMPOSITE_STATS:
        result = _project_composite(db, player_id, opponent_team_id, COMPOSITE_STATS[key], is_home, as_of, config)
    else:
        stat_col = VALID_STATS.get(key)
        if not stat_col:
            return {"error": f"Invalid prop_type '{prop_type}'. Use one of: "
                             f"{', '.join([*VALID_STATS, *COMPOSITE_STATS])}"}
        result = project_player_stat(
            db, player_id, opponent_team_id, stat_col, is_home, as_of=as_of, config=config
        )
    if result is None:
        return {"error": f"No recent game data with minutes played found for player ID {player_id}"}

    projected = result["projected"]
    sd = result["sd"]

    likelihood = None
    if line is not None and direction is not None:
        # Probability from the projected distribution rather than counting how
        # many of the last 10 games cleared the line. The old approach ignored
        # the projection entirely and quantised to 10% steps.
        # `market` was `stat_type`, a name that doesn't exist in this function,
        # so EVERY NBA projection requested with a line raised NameError - the
        # detail endpoint returned 500 and the overlay and slip showed no
        # probability. Hidden by the NBA offseason; found by the bet-snapshot
        # test (tests/test_bet_api.py), which is the first test to ask for an
        # NBA probability.
        likelihood = as_likelihood(
            hit_probability(projected, sd, float(line), direction,
                            skewed=config.skewed_probability,
                            market=(prop_type or "").upper())
        )

    ladder = probability_ladder(projected, sd, skewed=config.skewed_probability,
                                market=(prop_type or "").upper())

    return {
        "projected_stat": round(projected, 1),
        "upper_bound": round(projected + sd, 1),
        "lower_bound": round(max(0, projected - sd), 1),
        "likelihood": likelihood,
        "fair_line": ladder["fair_line"] if ladder else None,
        "ladder": ladder,
        "consistency": consistency.rate("nba", (prop_type or "").upper(), projected, sd),
        "breakdown": result.get("breakdown"),
        "recent_games": result.get("recent_games"),
        "analysis": {
            "recent_avg": result["recent_avg"],
            "vs_opponent_avg": result["vs_opponent_avg"],
            "home_avg": result["home_avg"],
            "away_avg": result["away_avg"],
            "projected_minutes": result["projected_minutes"],
            "games_in_pool": result["games_in_pool"],
        },
    }
