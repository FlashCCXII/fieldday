"""
Player props for league-generic leagues (NHL, MLB; soccer when a player-stat
source is connected).

Each market is a weighted sum of the league's own stat keys (stored per
player-game in league_player_game_stats.stats), so a new market is a line in
MARKETS, not code. Projection, for one player and market:

  form       recency-weighted mean of his last N games in which the market
             applies to him (half-life 4 games) - the same shape as the
             NFL/NBA engines' first step
  opponent   how much the opponent concedes in this market to players of his
             group, per game over its last 10, against the league average -
             shrunk toward 1 by sample size and capped at +-15%
  spread     every market here is a COUNT (goals, shots, hits, strikeouts),
             so the distribution is a negative binomial: Poisson when the
             player's games don't vary more than a Poisson would, wider
             when they do. A 1.5 line is "2 or more" - integer outcomes,
             not a curve through 1.5.

Not yet (stated so nobody assumes otherwise): ice time / batting order
changes, line combinations, the opposing goalie or pitcher in particular,
park factors. None has been backtested here yet - analysis/ has the tools.
"""
import math
from datetime import date
from typing import Dict, List, Optional

from sqlalchemy import desc

from core.projection_math import as_likelihood
from core.request_cache import session_memo

N_GAMES = 10
HALF_LIFE = 4.0
OPP_GAMES = 10
OPP_SHRINK = 10.0
OPP_CAP = 0.15

# group: who the market applies to. stats: {stat key: weight}.
# extra: offered but not shown by default ("+ Add stat" on the overlay).
# dist "normal": continuous or signed values (minutes, fantasy scores), priced
# from a normal curve with the player's own spread rather than a count model.
#
# Fantasy scores use PrizePicks' scoring, which is what people compare to:
#   hitter   1B 3, 2B 5, 3B 8, HR 10, R 2, RBI 2, BB 2, HBP 2, SB 5
#            (as box-score keys: singles = hits - 2B - 3B - HR)
#   pitcher  W 6, quality start 4, ER -3, K 3, out 1
MARKETS: Dict[str, Dict[str, dict]] = {
    # College football (CFBD box scores, database/cfb_seeder.py). Same market
    # keys as the NFL so labels, odds mapping and the UI carry over. Groups
    # come from the position read off his usage (cfb_source.infer_position).
    "cfb": {
        "PASSING_YARDS": {"group": "passer", "stats": {"passYds": 1}},
        "PASSING_TDS": {"group": "passer", "stats": {"passTD": 1}},
        "PASS_COMPLETIONS": {"group": "passer", "stats": {"passCmp": 1}},
        "PASS_ATTEMPTS": {"group": "passer", "stats": {"passAtt": 1}},
        "INTERCEPTIONS": {"group": "passer", "stats": {"passInt": 1}, "extra": True},
        "PASS_RUSH_YARDS": {"group": "passer", "stats": {"passYds": 1, "rushYds": 1}, "extra": True},
        "RUSHING_YARDS": {"group": "rusher", "stats": {"rushYds": 1}},
        "RUSHING_ATTEMPTS": {"group": "rusher", "stats": {"rushAtt": 1}},
        "RUSH_REC_YARDS": {"group": "rusher", "stats": {"rushYds": 1, "recYds": 1}, "extra": True},
        "RECEIVING_YARDS": {"group": "receiver", "stats": {"recYds": 1}},
        "RECEPTIONS": {"group": "receiver", "stats": {"rec": 1}},
    },
    "nhl": {
        "SHOTS_ON_GOAL": {"group": "skater", "stats": {"sog": 1}},
        "POINTS": {"group": "skater", "stats": {"points": 1}},
        "GOALS": {"group": "skater", "stats": {"goals": 1}},
        "ASSISTS": {"group": "skater", "stats": {"assists": 1}},
        "BLOCKED_SHOTS": {"group": "skater", "stats": {"blockedShots": 1}},
        "HITS": {"group": "skater", "stats": {"hits": 1}},
        "TIME_ON_ICE": {"group": "skater", "stats": {"toiMin": 1}, "dist": "normal", "extra": True},
        "FACEOFFS_WON": {"group": "skater", "stats": {"faceoffsWon": 1}, "extra": True},
        "POWER_PLAY_POINTS": {"group": "skater", "stats": {"powerPlayPoints": 1}, "extra": True},
        "POWER_PLAY_GOALS": {"group": "skater", "stats": {"powerPlayGoals": 1}, "extra": True},
        "SAVES": {"group": "goalie", "stats": {"saves": 1}},
        "GOALS_AGAINST": {"group": "goalie", "stats": {"goalsAgainst": 1}},
    },
    "wnba": {
        "POINTS": {"group": "player", "stats": {"points": 1}},
        "REBOUNDS": {"group": "player", "stats": {"rebounds": 1}},
        "ASSISTS": {"group": "player", "stats": {"assists": 1}},
        "THREES": {"group": "player", "stats": {"threes": 1}},
        "PRA": {"group": "player", "stats": {"points": 1, "rebounds": 1, "assists": 1}},
        "STEALS": {"group": "player", "stats": {"steals": 1}},
        "BLOCKS": {"group": "player", "stats": {"blocks": 1}},
        "TURNOVERS": {"group": "player", "stats": {"turnovers": 1}},
    },
    "mlb": {
        "HITTER_FANTASY": {"group": "batter", "dist": "normal",
                           "stats": {"hits": 3, "doubles": 2, "triples": 5, "homeRuns": 7, "runs": 2, "rbi": 2,
                                     "baseOnBalls": 2, "hitByPitch": 2, "stolenBases": 5}},
        "HITS": {"group": "batter", "stats": {"hits": 1}},
        "TOTAL_BASES": {"group": "batter", "stats": {"totalBases": 1}},
        "HITS_RUNS_RBIS": {"group": "batter", "stats": {"hits": 1, "runs": 1, "rbi": 1}},
        "HOME_RUNS": {"group": "batter", "stats": {"homeRuns": 1}},
        "RBIS": {"group": "batter", "stats": {"rbi": 1}},
        "RUNS": {"group": "batter", "stats": {"runs": 1}},
        "BATTER_STRIKEOUTS": {"group": "batter", "stats": {"strikeOuts": 1}},
        "SINGLES": {"group": "batter", "stats": {"hits": 1, "doubles": -1, "triples": -1, "homeRuns": -1}, "extra": True},
        "DOUBLES": {"group": "batter", "stats": {"doubles": 1}, "extra": True},
        "PLATE_APPEARANCES": {"group": "batter", "stats": {"plateAppearances": 1}, "extra": True},
        "BATTER_WALKS": {"group": "batter", "stats": {"baseOnBalls": 1}, "extra": True},
        "STOLEN_BASES": {"group": "batter", "stats": {"stolenBases": 1}, "extra": True},
        "PITCHER_STRIKEOUTS": {"group": "pitcher", "stats": {"p_strikeOuts": 1}},
        "PITCHER_FANTASY": {"group": "pitcher", "dist": "normal",
                            "stats": {"p_wins": 6, "p_qualityStart": 4, "p_earnedRuns": -3, "p_strikeOuts": 3, "p_outs": 1}},
        "PITCHER_OUTS": {"group": "pitcher", "stats": {"p_outs": 1}},
        "HITS_ALLOWED": {"group": "pitcher", "stats": {"p_hits": 1}},
        "EARNED_RUNS": {"group": "pitcher", "stats": {"p_earnedRuns": 1}},
        "BATTERS_FACED": {"group": "pitcher", "stats": {"p_battersFaced": 1}},
        "WALKS_ALLOWED": {"group": "pitcher", "stats": {"p_baseOnBalls": 1}, "extra": True},
        "PITCHES_THROWN": {"group": "pitcher", "stats": {"p_pitchesThrown": 1}, "extra": True},
        "PITCHER_STRIKES": {"group": "pitcher", "stats": {"p_strikes": 1}, "extra": True},
        "PITCHER_BALLS": {"group": "pitcher", "stats": {"p_balls": 1}, "extra": True},
    },
}


# Soccer (ESPN match stats, gamelines/espn_soccer.py): one market set for every
# competition. Outfield players share "outfield"; their display group is their
# position (forward / midfielder / defender).
from gamelines.soccer_identity import SOCCER_LEAGUES, club_team_ids, player_league, stat_leagues  # noqa: E402

SOCCER_MARKETS = {
    "SHOTS": {"group": "outfield", "stats": {"totalShots": 1}},
    "SHOTS_ON_TARGET": {"group": "outfield", "stats": {"shotsOnTarget": 1}},
    "GOALS": {"group": "outfield", "stats": {"totalGoals": 1}},
    "ASSISTS": {"group": "outfield", "stats": {"goalAssists": 1}},
    "PASSES": {"group": "outfield", "stats": {"totalPasses": 1}},
    "GOALS_ASSISTS": {"group": "outfield", "stats": {"totalGoals": 1, "goalAssists": 1}, "extra": True},
    "TACKLES": {"group": "outfield", "stats": {"totalTackles": 1}, "extra": True},
    "FOULS": {"group": "outfield", "stats": {"foulsCommitted": 1}, "extra": True},
    "SAVES": {"group": "keeper", "stats": {"saves": 1}},
    "GOALS_AGAINST": {"group": "keeper", "stats": {"goalsConceded": 1}, "extra": True},
}
for _lg in SOCCER_LEAGUES:
    MARKETS[_lg] = SOCCER_MARKETS


def market(league: str, key: str) -> Optional[dict]:
    return MARKETS.get(league, {}).get((key or "").upper())


def value(spec: dict, stats: dict) -> Optional[float]:
    """The market's value in one game, or None when the player didn't take
    part in that phase (a pitcher's batting line; a batter's pitching)."""
    keys = list(spec["stats"])
    if not any(k in stats for k in keys):
        return None
    return float(sum(w * float(stats.get(k) or 0) for k, w in spec["stats"].items()))


def group_of(league: str, position: Optional[str]) -> List[str]:
    pos = (position or "").upper()
    if league == "nhl":
        return ["goalie"] if pos == "G" else ["skater"]
    if league == "mlb":
        if pos in ("TWP", "TWO-WAY PLAYER"):
            return ["batter", "pitcher"]
        return ["pitcher"] if pos == "P" else ["batter"]
    if league == "wnba":
        return ["player"]
    if league in SOCCER_LEAGUES:
        return {"G": ["keeper"], "D": ["defender", "outfield"], "M": ["midfielder", "outfield"],
                "F": ["forward", "outfield"]}.get(pos, ["outfield"])
    if league == "cfb":
        return {"QB": ["passer", "rusher"], "RB": ["rusher", "receiver"], "WR": ["receiver"],
                "TE": ["receiver"]}.get(pos, [])
    return []


def markets_for(league: str, position: Optional[str], include_extra: bool = False) -> List[str]:
    """Markets for his position - the default set, or every one offered."""
    groups = group_of(league, position)
    return [k for k, m in MARKETS.get(league, {}).items()
            if m["group"] in groups and (include_extra or not m.get("extra"))]


def over_prob(spec: Optional[dict], mean: float, var: float, line: float) -> float:
    """P(value > line): a count model for counts, a normal for continuous / signed markets."""
    if spec and spec.get("dist") == "normal":
        from statistics import NormalDist
        sd = math.sqrt(max(var, (0.12 * abs(mean)) ** 2, 0.25))
        return 1 - NormalDist(mean, sd).cdf(line)
    return nb_over(mean, var, line)


# --- counts -------------------------------------------------------------------

def nb_over(mean: float, var: float, line: float) -> float:
    """P(X > line) for a count with this mean/variance: Poisson when var <= mean,
    else negative binomial (r = mean^2 / (var - mean))."""
    if mean <= 0:
        return 0.0
    k = int(math.floor(line))
    if k < 0:
        return 1.0
    if var <= mean * 1.02:
        term, cum = math.exp(-mean), 0.0
        for i in range(k + 1):
            if i:
                term *= mean / i
            cum += term
        return max(0.0, min(1.0, 1 - cum))
    r = mean * mean / (var - mean)
    p = r / (r + mean)                     # success prob
    # P(X=0) = p^r ; P(X=i) = P(X=i-1) * (i-1+r)/i * (1-p)
    term = math.exp(r * math.log(p))
    cum = 0.0
    for i in range(k + 1):
        if i:
            term *= (i - 1 + r) / i * (1 - p)
        cum += term
    return max(0.0, min(1.0, 1 - cum))


LADDER_MAX_POINTS = 241        # same cap as the NFL ladder (core/projection_math.py)


def _over_probs(spec: Optional[dict], mean: float, var: float, lines: List[float]) -> List[float]:
    """over_prob for every line, with one pass over a count's distribution
    (same terms in the same order as nb_over, so a rung equals a single-line price)."""
    if (spec and spec.get("dist") == "normal") or mean <= 0:
        return [over_prob(spec, mean, var, ln) for ln in lines]
    top = int(math.floor(max(lines)))
    if top < 0:
        return [1.0 for _ in lines]
    cum, total = [], 0.0
    if var <= mean * 1.02:
        term = math.exp(-mean)
        for i in range(top + 1):
            if i:
                term *= mean / i
            total += term
            cum.append(total)
    else:
        r = mean * mean / (var - mean)
        p = r / (r + mean)
        term = math.exp(r * math.log(p))
        for i in range(top + 1):
            if i:
                term *= (i - 1 + r) / i * (1 - p)
            total += term
            cum.append(total)
    out = []
    for ln in lines:
        k = int(math.floor(ln))
        out.append(1.0 if k < 0 else max(0.0, min(1.0, 1 - cum[k])))
    return out


def ladder(mean: float, var: float, spec: Optional[dict] = None):
    """
    Rungs every 1.0 on .5 lines, centred on the projection out to about 3 sd.

    FIXED 1 Dec 2026: the ladder started at mean - 3 sd and stopped after 40
    rungs. Fine for shots or hits, but a yardage market (sd ~50) never got
    near its mean: Arch Manning's passing yards (projection 191) offered a
    "fair line" of 78.5, the highest rung it had, and every realistic line
    fell off the ladder into a request each.
    """
    sd = math.sqrt(max(var, mean, 1e-9))
    centre = math.floor(mean) + 0.5
    half = min(LADDER_MAX_POINTS // 2, int(math.ceil(3 * sd)))
    lo = max(0.5, centre - half)
    hi = max(lo + 2, centre + half)
    lines = [lo + i for i in range(int(round(hi - lo)) + 1)]
    probs = _over_probs(spec, mean, var, lines)
    best = min(range(len(lines)), key=lambda i: (abs(probs[i] - 0.5), lines[i]))
    return {"fair_line": lines[best], "fair_p_over": round(probs[best], 3), "start": lines[0], "step": 1.0,
            "over_pct": [as_likelihood(p)["percentage"] for p in probs],
            "under_pct": [as_likelihood(1 - p)["percentage"] for p in probs]}


# --- data --------------------------------------------------------------------------

# --- speed (1 Dec 2026) -------------------------------------------------------------
# A CFB player's projection summary took ~11 s cold and ~3 s warm on a laptop
# (several times that on the 0.5-CPU server): every market re-read the same
# rows. "His last games", "what the opponent conceded" and the league
# averages are now read once per request for all markets, and the two
# league-wide reads (averages, opponent table) are shared across requests for
# an hour. The numbers are unchanged; tests/test_props_speed.py checks that.
_SHARED: Dict[tuple, tuple] = {}
_SHARED_TTL = 3600
_SHARED_LOCK = __import__("threading").Lock()


def clear_caches():
    """Drop the cross-request caches (tests that change data mid-run; nothing else needs it)."""
    with _SHARED_LOCK:
        _SHARED.clear()


def _shared(key: tuple, live: bool, build):
    """build() once per key: for an hour when live, for good when it's an as-of (backtest) date.
    One build at a time, so two requests that miss together don't both pay for it."""
    import time as _t
    hit = _SHARED.get(key)
    if hit and (not live or _t.time() - hit[0] < _SHARED_TTL):
        return hit[1]
    with _SHARED_LOCK:
        hit = _SHARED.get(key)
        if hit and (not live or _t.time() - hit[0] < _SHARED_TTL):
            return hit[1]
        val = build()
        if len(_SHARED) > 64:
            _SHARED.clear()
        _SHARED[key] = (_t.time(), val)
        return val


def _today():
    from core.clock import sports_today
    return sports_today()


@session_memo
def _position(db, player_id) -> Optional[str]:
    from gamelines.models import LeaguePlayer
    return db.query(LeaguePlayer.position).filter(LeaguePlayer.id == player_id).scalar()


@session_memo
def _abbrs(db, league) -> dict:
    from gamelines.models import LeagueTeam
    return dict(db.query(LeagueTeam.id, LeagueTeam.abbr).filter(LeagueTeam.league.in_(stat_leagues(league))).all())


@session_memo
def _recent(db, league, player_id, before: Optional[date], limit=40):
    from gamelines.models import LeagueGame, LeaguePlayerGameStat as S
    # Soccer: every competition's matches (one player across EPL, UCL...).
    q = (db.query(S, LeagueGame).join(LeagueGame, LeagueGame.id == S.game_id)
         .filter(S.league.in_(stat_leagues(league)), S.player_id == player_id, LeagueGame.home_score.isnot(None)))
    if before is not None:
        q = q.filter(LeagueGame.game_date < before)
    return q.order_by(desc(LeagueGame.game_date)).limit(limit).all()


def _league_avgs(db, league, before) -> Dict[str, Optional[float]]:
    """Every market's mean per TEAM-GAME (what one side's players produce) from one read."""
    from gamelines.models import LeagueGame, LeaguePlayerGameStat as S

    def build():
        q = (db.query(S.game_id, S.team_id, S.stats).join(LeagueGame, LeagueGame.id == S.game_id)
             .filter(S.league.in_(stat_leagues(league)), LeagueGame.home_score.isnot(None)))
        if before is not None:
            q = q.filter(LeagueGame.game_date < before)
        rows = q.order_by(desc(LeagueGame.game_date)).limit(6000).all()
        specs = MARKETS[league]
        per = {m: {} for m in specs}
        for gid, tid, stats in rows:
            st = stats or {}
            for m, spec in specs.items():
                v = value(spec, st)
                if v is not None:
                    d = per[m]
                    d[(gid, tid)] = d.get((gid, tid), 0.0) + v
        return {m: (sum(d.values()) / len(d) if d else None) for m, d in per.items()}

    return _shared(("avg", league, before, _today() if before is None else None), before is None, build)


def _league_avg(db, league, mkey, before) -> Optional[float]:
    """Mean per TEAM-GAME of what one side's players of this group produce."""
    return _league_avgs(db, league, before).get(mkey)


@session_memo
def _opponent_rows(db, league, opp_team_id, before):
    """The opponent's last OPP_GAMES games and what the other side recorded in them (every market)."""
    from sqlalchemy import or_
    from gamelines.models import LeagueGame, LeaguePlayerGameStat as S
    club = club_team_ids(db, league, opp_team_id)   # soccer: the club in every competition
    gq = (db.query(LeagueGame.id).filter(LeagueGame.league.in_(stat_leagues(league)), LeagueGame.home_score.isnot(None),
                                          or_(LeagueGame.home_team_id.in_(club),
                                              LeagueGame.away_team_id.in_(club))))
    if before is not None:
        gq = gq.filter(LeagueGame.game_date < before)
    gids = [g for (g,) in gq.order_by(desc(LeagueGame.game_date)).limit(OPP_GAMES).all()]
    if not gids:
        return []
    return (db.query(S.game_id, S.stats).filter(S.league.in_(stat_leagues(league)), S.game_id.in_(gids),
                                                ~S.team_id.in_(club)).all())


@session_memo
def _opponent_allowed(db, league, mkey, opp_team_id, before):
    """(mean per game conceded to this group by opp_team_id, games)."""
    spec = MARKETS[league][mkey]
    rows = _opponent_rows(db, league, opp_team_id, before)
    if not rows:
        return None, 0
    per = {}
    for gid, stats in rows:
        v = value(spec, stats or {})
        if v is not None:
            per[gid] = per.get(gid, 0.0) + v
    return (sum(per.values()) / len(per), len(per)) if per else (None, 0)


def project(db, league: str, player_id: int, mkey: str, opponent_team_id: Optional[int],
            as_of: Optional[date] = None, opp_mode: Optional[str] = None, context: bool = True) -> Optional[dict]:
    spec = market(league, mkey)
    if spec is None:
        return None
    mkey = mkey.upper()
    rows = _recent(db, league, player_id, as_of)
    fill = None
    if league == "cfb":
        # CFBD lists a player only under categories he recorded something in:
        # a receiver's 0-catch game reads as 0, not as a game that didn't happen.
        from gamelines.cfb_source import fill_zeros
        pos = _position(db, player_id)
        fill = lambda stats: fill_zeros(stats, pos)  # noqa: E731
    games = []
    for st, g in rows:
        v = value(spec, fill(st.stats or {}) if fill else (st.stats or {}))
        if v is None:
            continue
        if spec["group"] == "pitcher" and not (st.stats or {}).get("p_outs") and not (st.stats or {}).get("p_battersFaced"):
            continue
        games.append((st, g, v))
        if len(games) >= N_GAMES:
            break
    if not games:
        return None
    # A starting pitcher's line isn't a reliever's: if his latest appearance
    # was a start, project from starts only (and vice versa).
    if spec["group"] == "pitcher":
        role = bool(games[0][0].starter)
        same = [x for x in games if bool(x[0].starter) == role]
        games = same or games
    vals = [v for _, _, v in games]
    w = [0.5 ** (i / HALF_LIFE) for i in range(len(vals))]
    mean = sum(a * b for a, b in zip(w, vals)) / sum(w)
    var = sum(wi * (v - mean) ** 2 for wi, v in zip(w, vals)) / sum(w) if len(vals) > 1 else mean
    form = mean

    factor, opp_note, defense_context = 1.0, None, None
    mode = opp_mode or OPP_MODE.get(league, "team")
    if opponent_team_id is not None:
        if mode == "position":
            pos = _position(db, player_id)
            factor, opp_note = position_factor(db, league, mkey, spec, opponent_team_id, as_of,
                                               pos_bucket(league, pos, spec["group"]))
        else:
            allowed, n = _opponent_allowed(db, league, mkey, opponent_team_id, as_of)
            avg = _league_avg(db, league, mkey, as_of)
            if allowed is not None and avg:
                raw = allowed / avg
                factor = 1 + (raw - 1) * n / (n + OPP_SHRINK)
                factor = min(1 + OPP_CAP, max(1 - OPP_CAP, factor))
                opp_note = f"opponent allows {raw:.0%} of the league average"
        if context:
            try:
                pos = _position(db, player_id)
                defense_context = context_line(db, league, mkey, spec, opponent_team_id, as_of,
                                               pos_bucket(league, pos, spec["group"]) if mode == "position" else None)
            except Exception:  # noqa: BLE001 - a missing context line never fails a projection
                defense_context = None
    mean = mean * factor if spec.get("dist") == "normal" else max(0.0, mean * factor)
    # Counts: at least Poisson spread. Continuous markets keep their own.
    var = var * factor * factor if spec.get("dist") == "normal" else max(var * factor * factor, mean)
    abbr = _abbrs(db, league)
    strip = []
    for st, g, v in games:
        home = g.home_team_id == st.team_id
        strip.append({"date": g.game_date.isoformat(), "opponent": abbr.get(g.away_team_id if home else g.home_team_id),
                      "is_home": home, "value": round(v, 1), "season": g.season})
    breakdown = [
        {"key": "form", "label": f"Last {len(vals)} games, recent weighted up", "kind": "start", "value": round(form, 2)},
    ]
    if factor != 1.0:
        breakdown.append({"key": "opponent", "label": "Opponent", "kind": "mult", "factor": round(factor, 3),
                          "delta": round(mean - form, 2), "note": opp_note})
    breakdown.append({"key": "final", "label": "Projection", "kind": "final", "value": round(mean, 2)})
    home_vals = [x["value"] for x in strip if x["is_home"]]
    away_vals = [x["value"] for x in strip if not x["is_home"]]
    avg = lambda xs: round(sum(xs) / len(xs), 2) if xs else round(form, 2)  # noqa: E731
    return {"mean": mean, "var": var, "form": form, "games": len(vals), "recent_games": strip,
            "defense_context": defense_context,
            "breakdown": breakdown, "home_avg": avg(home_vals), "away_avg": avg(away_vals),
            "recent_avg": round(sum(vals) / len(vals), 2)}


def price(db, league: str, player_id: int, mkey: str, opponent_team_id: Optional[int],
          line=None, direction=None, as_of=None) -> Optional[dict]:
    p = project(db, league, player_id, mkey, opponent_team_id, as_of)
    if p is None:
        return None
    mean, var = p["mean"], p["var"]
    spec = market(league, mkey)
    lad = ladder(mean, var, spec)
    likelihood = None
    if line is not None and direction is not None:
        po = over_prob(spec, mean, var, float(line))
        likelihood = as_likelihood(po if str(direction).upper() == "OVER" else 1 - po)
    sd = math.sqrt(max(var, 0.0))
    return {
        "projected_stat": round(mean, 2 if mean < 3 else 1),
        "upper_bound": round(mean + sd, 1),
        "lower_bound": round(max(0.0, mean - sd), 1),
        "likelihood": likelihood,
        "fair_line": lad["fair_line"],
        "ladder": lad,
        "breakdown": p["breakdown"],
        "recent_games": p["recent_games"],
        "analysis": {"recent_avg": p["recent_avg"], "vs_opponent_avg": "N/A",
                     "home_avg": p["home_avg"], "away_avg": p["away_avg"], "games_in_pool": p["games"]},
        "market_lines": [],
        # NFL-style "Allows the Nth-most ..." line (the panel already renders it).
        "defense_context": p.get("defense_context"),
    }


# --- opponent by position, NFL-style (docs/ABSENCE-ANALYSIS-PLAN.md, 1 Dec 2026) ------
#
# V0 (live everywhere until a league passes): what the opponent allowed per stat
# to the WHOLE side over its last 10 games, flat (_opponent_allowed above).
# V1 ("position"): what it allowed to the subject's POSITION over its last 6
# games, weights halving every 3, shrunk n/(n + 6) and capped like V0. The
# test is analysis/opponent_position_test.py; OPP_MODE flips per league only
# when that league passes.
OPP_MODE: Dict[str, str] = {}
OPP_POS_GAMES, OPP_POS_HALF_LIFE, OPP_POS_K, OPP_WINDOW_DAYS = 6, 3.0, 6.0, 180
BUCKET_NOUNS = {
    "nhl": {"F": "forwards", "D": "defensemen", "G": "goalies"},
    "wnba": {"G": "guards", "F": "forwards", "C": "centers"},
    "cfb": {"QB": "QBs", "RB": "RBs", "WR": "WRs", "TE": "TEs"},
    "mlb": {"batter": "batters", "pitcher": "pitchers"},
    **{lg: {"F": "forwards", "M": "midfielders", "D": "defenders", "G": "keepers"} for lg in SOCCER_LEAGUES},
}


def pos_bucket(league: str, position: Optional[str], group: str) -> Optional[str]:
    pos = (position or "").upper()
    if league == "nhl":
        return "G" if pos == "G" else "D" if pos == "D" else "F"
    if league == "wnba":
        return pos[:1] if pos[:1] in ("G", "F", "C") else "G"
    if league in SOCCER_LEAGUES:
        return pos if pos in ("G", "D", "M", "F") else "M"
    if league == "cfb":
        return pos if pos in ("QB", "RB", "WR", "TE") else None
    return group


def opponent_table(db, league: str, mkey: str, spec: dict, before: Optional[date]) -> dict:
    """
    For every team: what it conceded per game in this market, by position bucket
    (last OPP_POS_GAMES, decayed) and to the whole side (last OPP_GAMES, flat),
    plus the league averages. Soccer counts a club's matches in every competition.
    Every market is built in one read (opponent_tables) and shared across
    requests: for an hour live, for good at a backtest date.
    """
    end = before or _today()
    tables = _shared(("opp", league, end), before is None, lambda: _build_opponent_tables(db, league, end))
    return tables.get(mkey.upper()) or {"teams": {}, "pos_avg": {}, "team_avg": None,
                                        "team_key": tables.get("_team_key") or (lambda tid: tid)}


def _build_opponent_tables(db, league: str, end: date) -> dict:
    """One pass over the last OPP_WINDOW_DAYS of player lines -> opponent_table() for every market."""
    from datetime import timedelta
    from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat as S, LeagueTeam
    comps = stat_leagues(league)
    soccer = league in SOCCER_LEAGUES
    club = {}
    if soccer:
        club = dict(db.query(LeagueTeam.id, LeagueTeam.ext_id).filter(LeagueTeam.league.in_(comps)))
    tkey = (lambda tid: club.get(tid, tid)) if soccer else (lambda tid: tid)
    fill = None
    if league == "cfb":
        from gamelines.cfb_source import fill_zeros
        fill = fill_zeros
    specs = MARKETS.get(league, {})
    groups = {m: sp["group"] for m, sp in specs.items()}
    rows = (db.query(S.game_id, S.team_id, S.stats, LeaguePlayer.position, LeagueGame.game_date,
                     LeagueGame.home_team_id, LeagueGame.away_team_id)
            .join(LeagueGame, LeagueGame.id == S.game_id).join(LeaguePlayer, LeaguePlayer.id == S.player_id)
            .filter(S.league.in_(comps), LeagueGame.home_score.isnot(None), LeagueGame.game_date < end,
                    LeagueGame.game_date >= end - timedelta(days=OPP_WINDOW_DAYS))
            .yield_per(5000))                  # streamed: a CFB window is ~100,000 lines
    per = {m: {} for m in specs}   # market -> (conceding team key, game) -> {"date", bucket: sum, "_all": sum}
    # value() inlined (same arithmetic, same order): ~100,000 lines x every market.
    compiled = [(m, tuple(sp["stats"]), tuple(sp["stats"].items()), groups[m]) for m, sp in specs.items()]
    buckets_of = {}
    for gid, tid, stats, pos, gdate, home, away in rows:
        st = fill(stats or {}, pos) if fill else (stats or {})
        conceding = tkey(away if tid == home else home)
        for m, keys, items, grp in compiled:
            for k in keys:
                if k in st:
                    break
            else:
                continue
            v = float(sum(w * float(st.get(k) or 0) for k, w in items))
            rec = per[m].setdefault((conceding, gid), {"date": gdate})
            bk = (pos, grp)
            if bk not in buckets_of:
                buckets_of[bk] = pos_bucket(league, pos, grp)
            b = buckets_of[bk]
            if b is not None:
                rec[b] = rec.get(b, 0.0) + v
            rec["_all"] = rec.get("_all", 0.0) + v
    out = {m: _summarise_table(p, tkey) for m, p in per.items()}
    out["_team_key"] = tkey
    return out


def _summarise_table(per: dict, tkey) -> dict:
    by_team = {}
    for (team, gid), rec in per.items():
        by_team.setdefault(team, []).append(rec)
    buckets = sorted({b for rec in per.values() for b in rec if b not in ("date", "_all")})
    out, pos_avg_parts, all_parts = {}, {b: [] for b in buckets}, []
    for team, recs in by_team.items():
        recs.sort(key=lambda r: r["date"], reverse=True)
        recent6, recent10 = recs[:OPP_POS_GAMES], recs[:OPP_GAMES]
        w = [0.5 ** (i / OPP_POS_HALF_LIFE) for i in range(len(recent6))]
        entry = {"pos": {}, "team": (sum(r.get("_all", 0.0) for r in recent10) / len(recent10), len(recent10))}
        for b in buckets:
            vals = [r.get(b, 0.0) for r in recent6]
            entry["pos"][b] = (sum(x * y for x, y in zip(w, vals)) / sum(w), len(vals))
            pos_avg_parts[b] += [r.get(b, 0.0) for r in recs]
        all_parts += [r.get("_all", 0.0) for r in recs]
        out[team] = entry
    return {"teams": out, "pos_avg": {b: (sum(v) / len(v) if v else None) for b, v in pos_avg_parts.items()},
            "team_avg": (sum(all_parts) / len(all_parts)) if all_parts else None, "team_key": tkey}


def position_factor(db, league, mkey, spec, opp_team_id, before, bucket):
    """V1: (factor, note) from what the opponent allowed to this bucket."""
    if bucket is None:
        return 1.0, None
    t = opponent_table(db, league, mkey, spec, before)
    entry = t["teams"].get(t["team_key"](opp_team_id))
    avg = t["pos_avg"].get(bucket)
    if not entry or bucket not in entry["pos"] or not avg:
        return 1.0, None
    allowed, n = entry["pos"][bucket]
    raw = allowed / avg
    f = 1 + (raw - 1) * n / (n + OPP_POS_K)
    f = min(1 + OPP_CAP, max(1 - OPP_CAP, f))
    noun = BUCKET_NOUNS.get(league, {}).get(bucket, bucket)
    return f, f"opponent allows {raw:.0%} of the league average to {noun}"


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def context_line(db, league, mkey, spec, opp_team_id, before, bucket=None) -> Optional[dict]:
    """
    NFL-style 'Allows the 2nd-most shots on goal to forwards (last 6 games, 9.4 per game)'.
    bucket None = the whole side over its last 10 (what V0 uses); a bucket = V1's numbers.
    """
    t = opponent_table(db, league, mkey, spec, before)
    k = t["team_key"](opp_team_id)
    if k not in t["teams"]:
        return None
    if bucket is None:
        vals = {team: e["team"] for team, e in t["teams"].items() if e["team"][1] >= 3}
    else:
        vals = {team: e["pos"].get(bucket) for team, e in t["teams"].items()
                if e["pos"].get(bucket) and e["pos"][bucket][1] >= 3}
    if k not in vals or len(vals) < 4:
        return None
    order = sorted(vals, key=lambda team: -vals[team][0])
    rank, of = order.index(k) + 1, len(order)
    per, games = vals[k]
    stat = mkey.replace("_", " ").lower()
    noun = BUCKET_NOUNS.get(league, {}).get(bucket) if bucket else None
    who = f" to {noun}" if noun else ""
    side = f"the {_ordinal(rank)}-most" if rank <= (of + 1) // 2 else f"the {_ordinal(of - rank + 1)}-fewest"
    return {"text": f"Allows {side} {stat}{who} (last {games} games, {per:.1f} per game)", "rank": rank, "of": of,
            "games": games, "per_game": round(per, 2), "group": noun or "team", "stat": stat}


# --- rosters ----------------------------------------------------------------------

# Default (trimmed) view per group: how many to show before "Full roster".
PRIMARY = {"nhl": {"skater": 12, "goalie": 1}, "mlb": {"batter": 9, "pitcher": 1}, "wnba": {"player": 8},
           "cfb": {"passer": 1, "rusher": 2, "receiver": 4},
           **{lg: {"forward": 3, "midfielder": 4, "defender": 4, "keeper": 1, "outfield": 3}
              for lg in ("epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl")}}
ROSTER_GAMES = 10


# Leagues whose seeder refreshes CURRENT rosters (and clears anyone on none),
# so the team a player is listed on is the truth and box scores only rank.
# CFB since 1 Dec 2026: CFBD's current-season roster (cfb_seeder.seed_current_teams).
ROSTERED_LEAGUES = {"nhl", "mlb", "wnba", "cfb"}
# Last season's games still rank players early in a season, but count for
# a quarter of this season's - who plays NOW is what decides the default view.
PREV_SEASON_WEIGHT = 0.25


def roster(db, league: str, game, team_id: int, is_home: bool) -> List[dict]:
    """
    Players for one side: the team's CURRENT roster (refreshed by the seeder),
    ranked within each group by recent usage (ice time / plate appearances /
    batters faced) over its last ROSTER_GAMES games, this season's games
    weighted well above last season's. MLB's listed probable starter is the
    primary pitcher. Usage and rank decide the default view; neither is shown.
    """
    from sqlalchemy import or_
    from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat as S
    # Soccer: the club's matches in every competition rank its players.
    club = club_team_ids(db, league, team_id)
    comps = stat_leagues(league)
    recent = (db.query(LeagueGame.id, LeagueGame.season)
              .filter(LeagueGame.league.in_(comps), LeagueGame.home_score.isnot(None),
                      LeagueGame.game_date <= game.game_date,
                      or_(LeagueGame.home_team_id.in_(club), LeagueGame.away_team_id.in_(club)))
              .order_by(desc(LeagueGame.game_date)).limit(ROSTER_GAMES).all())
    weight = {gid: (1.0 if season == game.season else PREV_SEASON_WEIGHT) for gid, season in recent}
    usage, apps, starts = {}, {}, {}
    if weight:
        for pid, gid, u, st in (db.query(S.player_id, S.game_id, S.usage, S.starter)
                                .filter(S.league.in_(comps), S.team_id.in_(club),
                                        S.game_id.in_(list(weight))).all()):
            w = weight[gid]
            usage[pid] = usage.get(pid, 0.0) + w * float(u or 0)
            apps[pid] = apps.get(pid, 0) + w
            starts[pid] = starts.get(pid, 0) + (1 if st else 0)
    listed = {pid for (pid,) in db.query(LeaguePlayer.id).filter(
        LeaguePlayer.league == player_league(league), LeaguePlayer.team_id.in_(club))}
    # Newcomers (traded in, signed, called up) have no games for THIS team
    # yet, so they'd rank last and drop out of the default view. Rate them on
    # their own most recent appearances, wherever they played.
    newcomers = [pid for pid in listed if pid not in apps]
    if newcomers:
        rows = (db.query(S.player_id, S.usage, S.starter, LeagueGame.season)
                .join(LeagueGame, LeagueGame.id == S.game_id)
                .filter(S.league.in_(comps), S.player_id.in_(newcomers), LeagueGame.home_score.isnot(None),
                        LeagueGame.game_date <= game.game_date)
                .order_by(desc(LeagueGame.game_date)).all())
        seen = {}
        for pid, u, st, season in rows:
            if seen.get(pid, 0) >= ROSTER_GAMES:
                continue
            seen[pid] = seen.get(pid, 0) + 1
            w = 1.0 if season == game.season else PREV_SEASON_WEIGHT
            usage[pid] = usage.get(pid, 0.0) + w * float(u or 0)
            apps[pid] = apps.get(pid, 0) + w
            starts[pid] = starts.get(pid, 0) + (1 if st else 0)
    # Rostered leagues: the current roster only - someone who played here last
    # season and has since left (or is on no roster) isn't shown. Elsewhere,
    # recent appearances count too.
    ids = listed if league in ROSTERED_LEAGUES and listed else (set(usage) | listed)
    players = db.query(LeaguePlayer).filter(LeaguePlayer.id.in_(list(ids))).all() if ids else []
    # A player since traded away still has rows for this team - drop him.
    players = [p for p in players if p.team_id is None or p.team_id in club]
    probable = None
    extra = game.extra or {}
    if league == "mlb":
        probable = (extra.get("probable_home") if is_home else extra.get("probable_away"))
    out = []
    by_group = {}
    for p in players:
        groups = group_of(league, p.position)
        g = groups[0] if groups else "other"
        per = usage.get(p.id, 0.0) / apps[p.id] if apps.get(p.id) else None
        # Weighted total: per-game workload x (season-weighted) appearances.
        score = (1e9 if probable and str(p.ext_id) == str(probable) else 0) + usage.get(p.id, 0.0)
        by_group.setdefault(g, []).append((score, p, per))
    limits = PRIMARY.get(league, {})
    for g, members in by_group.items():
        members.sort(key=lambda x: (-x[0], x[1].name))
        for rank, (score, p, per) in enumerate(members, start=1):
            out.append({"id": p.id, "name": p.name, "position": p.position, "position_group": g,
                        "depth_rank": rank, "usage": round(per, 1) if per is not None else None,
                        "usage_games": int(round(apps.get(p.id, 0))),
                        "is_primary": bool(rank <= limits.get(g, 0) and (apps.get(p.id) or score >= 1e9)),
                        "headshot_url": p.headshot_url, "props": markets_for(league, p.position),
                        "is_home": is_home, "team_id": team_id})
    order = {"skater": 0, "goalie": 1, "batter": 0, "pitcher": 1, "player": 0, "passer": 0, "rusher": 1, "receiver": 2,
             "forward": 0, "midfielder": 1, "defender": 2, "outfield": 3, "keeper": 4}
    out.sort(key=lambda r: (order.get(r["position_group"], 9), r["depth_rank"]))
    return out
