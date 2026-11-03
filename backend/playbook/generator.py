"""
Playbook (items 24, 24g): build a slip from strong picks under the user's
filters. Same numbers as everywhere else - the pool IS the Top Picks list
(hub/home.top_picks: every sport, calibrated chances, games not started,
healthy players in bookable roles, 5+ games), never a second model.

HOW A SLIP IS PICKED (24g)
  Floor     only picks with at least the user's chance (60 / 70 / 80, default
            70). Variety never goes below it.
  Pool      the top M qualifying picks, M ~ 3.5x the picks wanted.
  Sample    weighted by chance with a "temperature": a 78% pick is likelier
            than a 71% pick, but not certain. That is what makes Regenerate
            give a different slip instead of the same top of the ranking.
  Rules     one pick per game (unless allowed more), one per player, and
            optional one per team - as before.
  Recent    the client sends the picks from the last few slips it showed; a
            new slip keeps at most half of them (locked picks excepted).
  Seed      every result carries its seed: same seed + same filters + same
            pool = the same slip, so a slip can be reproduced or shared.
  Too few   when the pool can't give variety, the result says so in plain
            words instead of silently repeating.

WHAT WE SHOW (24g, 25)
  Average chance per pick, and the expected number of hits (the sum of the
  chances - valid even when picks are related). The all-picks-hit chance is
  only in Details, with a note when picks share a game.
"""
import math
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import List, Optional

CHANCE_CHOICES = (60, 70, 80)
DEFAULT_MIN_CHANCE = 70
MIN_LEGS, MAX_LEGS = 2, 8
POOL_FACTOR = 3.5         # sample from the top M = 3.5x picks wanted
TEMPERATURE = 4.0         # chance points: weight = exp((chance - best) / T)
RECENT_KEEP = 0.5         # a new slip keeps at most half of recently shown picks
VARIETY_FACTOR = 3        # fewer qualifying picks than 3x wanted = say so
WINDOWS = {"today": 0, "tomorrow": 1, "week": 7}
# Skip players with fewer games than this in our data (all seasons): early in
# a season the pool fills with rookies whose "recent form" is a game or two.
# A player the user names under "must include" is exempt.
MIN_GAMES_DEFAULT = 5


@dataclass
class Filters:
    sports: List[str] = field(default_factory=list)      # empty = all
    legs: int = 3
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
    recent_keys: List[str] = field(default_factory=list)      # picks from the last few slips shown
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


def _rank_key(p):
    return (-(p.get("probability") or 0), -abs(p.get("gap_sds") or 0), key_of(p))


def _player_of_key(k: str) -> str:
    lg, _game_id, pid, *_ = (k.split(":") + ["", "", ""])[:4]
    return f"{lg}:{pid}"


def summary_line(chosen) -> str:
    """'4 picks from 4 different NHL games.' (item 25c)"""
    n, games = len(chosen), len({_game(c) for c in chosen})
    if not n:
        return ""
    sports = sorted({c["league"].upper() for c in chosen})
    picks = "1 pick" if n == 1 else f"{n} picks"
    where = "1 game" if games == 1 else f"{games} different games" if games == n else f"{games} games"
    if len(sports) == 1:
        where = where.replace("game", f"{sports[0]} game")
        return f"{picks} from {where}."
    return f"{picks} from {where} ({', '.join(sports)})."


def generate(pool: List[dict], f: Filters, today: date) -> dict:
    legs_wanted = max(MIN_LEGS, min(MAX_LEGS, int(f.legs)))
    min_chance = f.min_chance if f.min_chance is not None else DEFAULT_MIN_CHANCE
    seed = f.seed if f.seed is not None else random.SystemRandom().randrange(1, 2**31)
    rng = random.Random(seed)
    by_key = {key_of(p): p for p in pool}

    eligible = sorted((p for p in pool if _passes(p, f, today, min_chance)), key=_rank_key)
    chosen, notes = [], []
    for k in f.locked:
        if k in by_key and k not in f.exclude_keys:
            chosen.append(by_key[k])
    for player in f.must_players:
        if any(_player(c) == player for c in chosen):
            continue
        # Exempt from the minimum-games rule: they asked for this player.
        theirs = sorted((p for p in pool if _player(p) == player and _passes(p, f, today, min_chance, False)),
                        key=_rank_key)
        if theirs:
            chosen.append(theirs[0])
        else:
            who = next((p.get("player_name") for p in pool if _player(p) == player), None) or player.split(":", 1)[1]
            notes.append(f"No pick for {who} matches these filters.")

    def fits(p) -> bool:
        if any(key_of(c) == key_of(p) or _player(c) == _player(p) for c in chosen):
            return False
        if sum(1 for c in chosen if _game(c) == _game(p)) >= max(1, f.max_per_game):
            return False
        if f.one_per_team and any(_team(c) == _team(p) for c in chosen):
            return False
        return True

    # Recent picks (by player): at most half of the open spots may repeat them.
    locked_players = {_player(c) for c in chosen}
    recent = {_player_of_key(k) for k in f.recent_keys} - locked_players
    open_spots = max(0, legs_wanted - len(chosen))
    budget = int(open_spots * RECENT_KEEP)
    repeated = False

    def draw(cands, allow_recent_over_budget=False):
        nonlocal budget, repeated
        cands = list(cands)
        while len(chosen) < legs_wanted:
            ok = [p for p in cands if fits(p) and (_player(p) not in recent or budget > 0 or allow_recent_over_budget)]
            if not ok:
                return
            best = max(p.get("probability") or 0 for p in ok)
            weights = [math.exp(((p.get("probability") or 0) - best) / TEMPERATURE) for p in ok]
            r, acc, pick = rng.random() * sum(weights), 0.0, ok[-1]
            for p, w in zip(ok, weights):
                acc += w
                if r <= acc:
                    pick = p
                    break
            chosen.append(pick)
            cands.remove(pick)
            if _player(pick) in recent:
                if budget > 0:
                    budget -= 1
                else:
                    repeated = True

    m = max(legs_wanted, math.ceil(POOL_FACTOR * legs_wanted))
    draw(eligible[:m])
    if len(chosen) < legs_wanted:           # one-per-game etc. used up the top M
        draw(eligible[m:])
    if len(chosen) < legs_wanted:           # only repeats left: fill, and say so
        draw(eligible, allow_recent_over_budget=True)

    # Distinct players held back only by the minimum-games rule.
    skipped_new = len({_player(p) for p in pool
                       if not _experienced(p, f) and _passes(p, f, today, min_chance, False)})
    if len(eligible) < VARIETY_FACTOR * legs_wanted:
        notes.append(f"Only {len(eligible)} picks match. Add more sports or lower the minimum chance.")
    elif repeated:
        notes.append("Not enough new picks, so some repeat. Add more sports or lower the minimum chance.")
    loosen = []
    if len(chosen) < legs_wanted:
        if f.max_per_game <= 1:
            loosen.append("allow more than one pick per game")
        if min_chance > CHANCE_CHOICES[0]:
            loosen.append("lower the minimum chance")
        if f.sports or f.include_games or f.include_teams:
            loosen.append("add more sports or games")
        if skipped_new:
            loosen.append("allow players with fewer games")
        if f.window == "today":
            loosen.append("look beyond today")
        if f.include_markets or f.exclude_markets or f.side or f.posted_only:
            loosen.append("allow more stats or both sides")

    chances = [(c.get("probability") or 0) / 100 for c in chosen]
    all_hit = math.prod(chances) if chances else None
    same_game = len({_game(c) for c in chosen}) < len(chosen)
    legs = [{**c, "key": key_of(c), "locked": key_of(c) in f.locked} for c in chosen]
    return {
        "legs": legs,
        "wanted": legs_wanted,
        "summary": summary_line(chosen),
        "avg_chance": round(100 * sum(chances) / len(chances)) if chances else None,
        "expected_hits": round(sum(chances), 1) if chances else None,
        "all_hit": round(100 * all_hit, 1) if all_hit is not None else None,
        "same_game": same_game,
        "seed": seed,
        "pool": len(eligible),
        "too_few": None if len(chosen) >= legs_wanted else {"have": len(chosen), "loosen": loosen},
        "notes": notes,
        "min_chance": min_chance,
        "min_games": f.min_games,
        "skipped_new": skipped_new,
    }
