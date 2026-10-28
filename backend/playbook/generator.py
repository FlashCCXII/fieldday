"""
Playbook (item 24): build a slip from the highest-likelihood picks under the
user's filters. Same numbers as everywhere else - the pool IS the Top Picks
list (hub/home.top_picks: every sport, calibrated chances, games not started,
healthy players in bookable roles), never a second model.

WHAT "BEST" MEANS (shown in the UI, not a black box)
  Primary   the CALIBRATED chance each leg hits on its side
            (core/top_picks.calibrated - the model's measured over-confidence
            corrected, so the generator doesn't systematically pick the legs
            the model is most wrong about)
  Style     safer     - chance only, min 60%
            balanced  - chance, plus a little for how far the projection
                        sits from the line, min 56%
            bigger    - leans on that gap more, min 52% (longer shots)
  Never     "best bet", guarantees, or value-vs-market claims (no odds model)

COMBINED ESTIMATE
  Product of the legs' chances. That assumes independence, which holds
  roughly when legs come from different games - the default (one per game).
  When same-game legs are allowed and chosen, the figure is labelled an
  estimate that ignores how those legs move together.

DETERMINISTIC: same filters + same pool = same slip. "Regenerate" passes a
seed that shuffles only among near-equal candidates.
"""
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import List, Optional

STYLES = {
    "safer": {"min": 60, "gap_weight": 0.0, "label": "Safer"},
    "balanced": {"min": 56, "gap_weight": 2.0, "label": "Balanced"},
    "bigger": {"min": 52, "gap_weight": 6.0, "label": "Bigger swing"},
}
MIN_LEGS, MAX_LEGS = 2, 8
NEAR_EQUAL = 1.0          # score points: candidates this close can swap on "Regenerate"
WINDOWS = {"today": 0, "tomorrow": 1, "week": 7}
# Skip players with fewer games than this in our data (all seasons): early in
# a season the pool fills with rookies whose "recent form" is a game or two.
# A player the user names under "must include" is exempt.
MIN_GAMES_DEFAULT = 5


@dataclass
class Filters:
    sports: List[str] = field(default_factory=list)      # empty = all
    legs: int = 3
    style: str = "balanced"
    include_games: List[str] = field(default_factory=list)   # "league:game_id"
    exclude_games: List[str] = field(default_factory=list)
    must_players: List[str] = field(default_factory=list)    # "league:player_id"
    never_players: List[str] = field(default_factory=list)
    include_teams: List[str] = field(default_factory=list)    # "league:ABBR" - only these, per sport
    exclude_teams: List[str] = field(default_factory=list)
    include_markets: List[str] = field(default_factory=list)
    exclude_markets: List[str] = field(default_factory=list)
    side: str = ""                                            # "", OVER, UNDER
    min_chance: Optional[int] = None
    max_per_game: int = 1
    one_per_team: bool = False
    window: str = "week"
    posted_only: bool = False
    min_games: int = MIN_GAMES_DEFAULT                        # 0 = anyone
    locked: List[str] = field(default_factory=list)           # leg keys to keep
    exclude_keys: List[str] = field(default_factory=list)     # legs swapped out / removed
    seed: Optional[int] = None


def key_of(p) -> str:
    return f"{p['league']}:{p['game_id']}:{p['player_id']}:{p['prop']}"


def _game(p) -> str:
    return f"{p['league']}:{p['game_id']}"


def _player(p) -> str:
    return f"{p['league']}:{p['player_id']}"


def _team(p) -> str:
    return f"{p['league']}:{p.get('team_abbr')}"


def _day(p):
    d = p.get("game_date")
    return date.fromisoformat(d) if isinstance(d, str) else d


def _split_market(key: str):
    """'nba:AST' -> ('nba', 'AST'); a bare 'AST' -> (None, 'AST') = every sport."""
    lg, _, m = str(key).rpartition(":")
    return (lg.lower() or None), m.upper()


def _market_ok(p, f: Filters) -> bool:
    """
    Markets are per sport ('nba:AST'), because hockey assists and NBA assists
    are different markets. Including markets narrows ONLY the sports they
    belong to: picking NBA points + rebounds leaves the NFL legs alone.
    A bare market name (older clients) applies to every sport.
    """
    lg, m = p["league"].lower(), str(p["prop"]).upper()
    inc = [_split_market(k) for k in f.include_markets]
    scoped = [x for x in inc if x[0] == lg]
    bare = [x for x in inc if x[0] is None]
    if scoped and (lg, m) not in scoped:
        return False
    if bare and not scoped and (None, m) not in bare:
        return False
    for xl, xm in (_split_market(k) for k in f.exclude_markets):
        if xm == m and xl in (None, lg):
            return False
    return True


def _experienced(p, f: Filters) -> bool:
    gp = p.get("games_played")
    return not f.min_games or gp is None or gp >= f.min_games


def _team_ok(p, f: Filters) -> bool:
    """
    Teams, like markets, narrow per sport: "only DAL (NBA)" keeps NBA legs to
    the Mavericks and leaves NFL/NHL legs alone. Excluded teams are out.
    """
    t = _team(p).lower()
    if t in {x.lower() for x in f.exclude_teams}:
        return False
    lg = p["league"].lower() + ":"
    only = {x.lower() for x in f.include_teams if x.lower().startswith(lg)}
    return not only or t in only


def _passes(p, f: Filters, today: date, min_chance: int, check_games: bool = True) -> bool:
    if check_games and not _experienced(p, f):
        return False
    if f.sports and p["league"] not in f.sports:
        return False
    if f.include_games and _game(p) not in f.include_games:
        return False
    if _game(p) in f.exclude_games or _player(p) in f.never_players or key_of(p) in f.exclude_keys:
        return False
    if not _market_ok(p, f):
        return False
    if not _team_ok(p, f):
        return False
    if f.side and p["direction"] != f.side:
        return False
    if f.posted_only and not p.get("line_book"):
        return False
    d = _day(p)
    if d is not None and not (today <= d <= today + timedelta(days=WINDOWS.get(f.window, 7))):
        return False
    return (p.get("probability") or 0) >= min_chance


def _score(p, style) -> float:
    return (p.get("probability") or 0) + STYLES[style]["gap_weight"] * abs(p.get("gap_sds") or 0)


def generate(pool: List[dict], f: Filters, today: date) -> dict:
    from hub.play_of_day import market_label, reason_for
    style = f.style if f.style in STYLES else "balanced"
    legs_wanted = max(MIN_LEGS, min(MAX_LEGS, int(f.legs)))
    min_chance = f.min_chance if f.min_chance is not None else STYLES[style]["min"]
    by_key = {key_of(p): p for p in pool}

    eligible = [p for p in pool if _passes(p, f, today, min_chance)]
    # Must-include players: their strongest eligible leg goes in first.
    chosen, notes = [], []
    for k in f.locked:
        if k in by_key and k not in f.exclude_keys:
            chosen.append(by_key[k])
    for player in f.must_players:
        if any(_player(c) == player for c in chosen):
            continue
        # Exempt from the minimum-games rule: they asked for this player.
        theirs = sorted((p for p in pool if _player(p) == player and _passes(p, f, today, min_chance, False)),
                        key=lambda p: -_score(p, style))
        if theirs:
            chosen.append(theirs[0])
        else:
            who = next((p.get("player_name") for p in pool if _player(p) == player), None) or player.split(":", 1)[1]
            notes.append(f"No pick for {who} fits these filters (sport, window, side or minimum chance).")

    ranked = sorted(eligible, key=lambda p: (-_score(p, style), key_of(p)))
    if f.seed is not None:
        # Shuffle within bands of near-equal scores only.
        rng = random.Random(f.seed)
        bands, cur = [], []
        for p in ranked:
            if cur and _score(cur[0], style) - _score(p, style) > NEAR_EQUAL:
                bands.append(cur)
                cur = []
            cur.append(p)
        if cur:
            bands.append(cur)
        ranked = [p for b in bands for p in rng.sample(b, len(b))]

    def fits(p) -> bool:
        if any(key_of(c) == key_of(p) or _player(c) == _player(p) for c in chosen):
            return False
        if sum(1 for c in chosen if _game(c) == _game(p)) >= max(1, f.max_per_game):
            return False
        if f.one_per_team and any(_team(c) == _team(p) for c in chosen):
            return False
        return True

    for p in ranked:
        if len(chosen) >= legs_wanted:
            break
        if fits(p):
            chosen.append(p)

    # Distinct players held back only by the minimum-games rule.
    skipped_new = len({_player(p) for p in pool
                       if not _experienced(p, f) and _passes(p, f, today, min_chance, False)})
    loosen = []
    if len(chosen) < legs_wanted:
        if f.max_per_game <= 1:
            loosen.append("allow more than one pick per game")
        if f.min_chance is not None or style == "safer":
            loosen.append("lower the minimum chance or pick a bigger-swing style")
        if f.sports or f.include_games or f.include_teams:
            loosen.append("add more sports or games")
        if skipped_new:
            loosen.append("allow players with fewer games")
        if f.window == "today":
            loosen.append("look beyond today")
        if f.include_markets or f.exclude_markets or f.side or f.posted_only:
            loosen.append("allow more markets or both sides")

    combined = 1.0
    for c in chosen:
        combined *= (c.get("probability") or 0) / 100
    same_game = len({_game(c) for c in chosen}) < len(chosen)
    legs = [{**c, "key": key_of(c), "locked": key_of(c) in f.locked,
             "reason": reason_for(c, market_label(c["prop"]))} for c in chosen]
    sports = sorted({c["league"].upper() for c in chosen})
    why = (f"Highest-likelihood legs ({STYLES[style]['label'].lower()} style) among "
           f"{', '.join(sports) if sports else 'available'} games, "
           f"{'one per game' if f.max_per_game <= 1 else f'up to {f.max_per_game} per game'}.")
    return {
        "legs": legs,
        "wanted": legs_wanted,
        "combined": round(100 * combined, 1) if chosen else None,
        "combined_note": ("Estimate - it treats the legs as independent, but legs from the same game "
                          "tend to move together." if same_game else
                          "Estimate - legs from different games, treated as independent."),
        "why": why,
        "pool": len(eligible),
        "too_few": None if len(chosen) >= legs_wanted else {"have": len(chosen), "loosen": loosen},
        "notes": notes,
        "style": style,
        "min_chance": min_chance,
        "min_games": f.min_games,
        "skipped_new": skipped_new,
    }
