"""
Which Top Picks are worth showing.

Pure functions with no database access, so the rules are testable on their own
and can be re-tuned later without touching the request path.

THE TWO COMPLAINTS THIS ANSWERS

1. "The same player shows up several times." Receiving yards and receptions
   for one receiver are nearly the same bet: when he has a big game both hit,
   when he doesn't, neither does. Listing both makes the list look longer than
   it is and double-counts one opinion. So there is ONE pick per player, the
   strongest, and at most PER_GAME_CAP from any one game.

2. "Some picks aren't even valid - the player wouldn't be listed on a
   sportsbook." The roster's "primary" flag is a DISPLAY rule (QB2, RB3, WR4,
   TE3 are all shown so people can find them) and was reused here, where the
   question is different: would a book post this prop at all? Live, the list's
   #2 pick was a 6.5-yard receiving line on a depth receiver, and no book posts
   that.

HOW "WOULD A BOOK LIST THIS?" IS APPROXIMATED

There is no odds feed, so the honest answer is unknowable today. Books aren't
arbitrary, though. Three things decide coverage, and all three can be measured:

    role      depth rank within the position group, by measured snaps (NFL)
              or minutes (NBA). Books cover QB1, the top two backs, the top
              three receivers, the top tight end, and an NBA rotation's top
              seven or so.
    workload  a floor on snaps or minutes, so a nominal WR3 who plays 15 snaps
              doesn't qualify on rank alone.
    line      a floor on the line itself per market. Books don't post a
              6.5-yard receiving prop; the smallest lines they tend to post sit
              around the values below.

When an odds feed lands, it replaces all three with the only definitive test:
the book either lists the prop or it doesn't. These thresholds are a stand-in
for that, kept in one place so they can be checked against real listings then.

DIRECTION AND PROBABILITY MUST AGREE

The recommended side used to be picked by `projected > line`, while the
probability shown came from a skewed (Gamma) or discrete (Poisson) model. For
a right-skewed market the mean sits above the median, so the two disagreed
often enough for the live list to recommend an OVER the model itself rated at
49% (Aaron Rodgers, passing TDs, over 0.5). The side is now the one the model
favours, and the pick needs at least MIN_PROBABILITY on that side.
"""

import math
from dataclasses import dataclass
from typing import Iterable, List, Optional

# --- Role: how deep into each position group a book goes ------------------
NFL_BOOKABLE_DEPTH = {"QB": 1, "RB": 2, "WR": 3, "TE": 1}
NBA_BOOKABLE_DEPTH = 7

# --- Workload floors -------------------------------------------------------
# NFL: offensive snaps per game over the player's own last appearances. A team
# runs roughly 60-65 plays, so these are about a third of snaps for backs (who
# split carries) and half for pass-catchers.
NFL_MIN_SNAPS = {"QB": 0.0, "RB": 20.0, "WR": 30.0, "TE": 30.0}
# NBA: minutes per game.
NBA_MIN_MINUTES = 18.0

# --- Line floors: the smallest line a book tends to post -----------------
MIN_LINE = {
    # NFL
    "PASSING_YARDS": 149.5,
    "PASSING_TDS": 0.5,
    "RUSHING_YARDS": 19.5,
    "RECEIVING_YARDS": 19.5,
    "RECEPTIONS": 1.5,
    "PASS_COMPLETIONS": 12.5,
    "PASS_ATTEMPTS": 19.5,
    "INTERCEPTIONS": 0.5,
    "RUSHING_ATTEMPTS": 6.5,
    "LONGEST_RECEPTION": 9.5,
    "RUSH_REC_YARDS": 29.5,
    "PASS_RUSH_YARDS": 159.5,
    "KICKING_POINTS": 4.5,
    "FIELD_GOALS_MADE": 0.5,
    # NBA
    "PTS": 7.5,
    "REB": 2.5,
    "AST": 1.5,
    "3PM": 0.5,
    "STL": 0.5,
    "BLK": 0.5,
    "TOV": 0.5,
    "PRA": 14.5,
    "PR": 9.5,
    "PA": 9.5,
    "RA": 4.5,
}

# --- Selection --------------------------------------------------------------
MIN_PROBABILITY = 52        # on the recommended side, in percent
PER_PLAYER_CAP = 1          # one opinion per player
PER_GAME_CAP = 4            # so one shootout can't fill the list


def is_bookable_role(league: str, group: Optional[str], depth_rank: Optional[int],
                     usage: Optional[float]) -> bool:
    """
    Whether a book would plausibly offer props on this player at all.

    Checked BEFORE projecting, which is also most of the speed-up: a WR4 or
    TE2 costs a full projection and could never be shown.
    """
    if depth_rank is None:
        return False
    if league == "nba":
        return depth_rank <= NBA_BOOKABLE_DEPTH and (usage or 0) >= NBA_MIN_MINUTES
    group = (group or "").upper()
    if group not in NFL_BOOKABLE_DEPTH:
        return False            # kickers, fullbacks, anything unmapped
    if depth_rank > NFL_BOOKABLE_DEPTH[group]:
        return False
    return (usage or 0) >= NFL_MIN_SNAPS[group]


def stand_in_line(recent_avg: float) -> float:
    """
    The line used when no book has posted one: the .5 line nearest recent form
    (never below 0.5), the way DFS apps post them. The nearest-half rounding it
    replaced (2 Dec 2026) made whole-number lines, so a result on the line was a
    push the site grades as void, while the probability counted it as an under
    win: "shots under 1.0" at 79% led the EPL list. The archive's stand-in line
    (history/archive.py) and the props ladder were already .5.
    """
    return max(0.5, math.floor(recent_avg) + 0.5)


def is_bookable_line(market: str, line: float) -> bool:
    """Whether a book would post a line this small for this market."""
    floor = MIN_LINE.get(market)
    return line is not None and (floor is None or line >= floor)


# Below this a line is "does he record one at all" (0.5): DFS apps post it
# OVER-ONLY - like anytime TD - because the usual result is zero. An UNDER
# there can't be played, so Top Picks never suggests one.
OVER_ONLY_BELOW = 1.0


def offered_side(line: float, direction: str) -> bool:
    """Whether a DFS app / book would let you take this side of this line."""
    return not (direction == "UNDER" and line is not None and line < OVER_ONLY_BELOW)


# Above this the model is over-confident, by a measured amount: across the
# NFL markets everything below ~70% sat within ~3 points of observed, while
# the 80-100% buckets hit 9-11 points LESS often than claimed (the cause is
# understood - core/projection_math.dispersion - and not yet fixed). Those
# picks are still the model's strongest, so they're SHOWN with the number
# pulled back to what such picks actually did, not hidden.
CALIBRATE_ABOVE = 70.0
CALIBRATE_SLOPE = 0.5          # 90 -> 80, 100 -> 85


def calibrated(pct):
    """The model's probability (percent, on its side) corrected for its measured over-confidence."""
    if pct is None:
        return None
    pct = float(pct)
    if pct <= CALIBRATE_ABOVE:
        return pct
    return CALIBRATE_ABOVE + CALIBRATE_SLOPE * (pct - CALIBRATE_ABOVE)


def favoured_side(p_over: float):
    """
    (direction, probability %) for the side the MODEL favours.

    From the probability, never from `projected > line`. For a skewed market
    those two can disagree, and the probability is the thing shown to the user.
    """
    pct = p_over * 100
    return ("OVER", pct) if pct >= 50 else ("UNDER", 100 - pct)


@dataclass
class Candidate:
    """What select() needs from a pick. The full TopPick rides along in `pick`."""
    player_id: object
    game_id: object
    score: float          # ranking key, larger is stronger
    probability: float
    pick: object = None


def posted(pick) -> bool:
    """Whether a pick (TopPick or its dict) is against a line a book posted, not our stand-in."""
    book = pick.get("line_book") if isinstance(pick, dict) else getattr(pick, "line_book", None)
    return bool(book)


def select(candidates: Iterable[Candidate], limit: int,
           per_player: int = PER_PLAYER_CAP, per_game: int = PER_GAME_CAP) -> List:
    """
    Strongest first, at most `per_player` per player and `per_game` per game.
    Picks against a line a book actually posted come before picks against our
    stand-in (recent form), whatever their strength (Dec 2026: 10 of the NBA's
    25 were stand-in steals, blocks and turnovers unders many apps don't offer).

    Greedy over the sorted list, which is exactly right here: each player keeps
    their single strongest pick, and a game only loses picks that are weaker
    than the ones it already has.
    """
    ordered = sorted(candidates, key=lambda c: (posted(c.pick), c.score), reverse=True)
    by_player, by_game, out = {}, {}, []
    for c in ordered:
        pk, gk = str(c.player_id), str(c.game_id)
        if by_player.get(pk, 0) >= per_player or by_game.get(gk, 0) >= per_game:
            continue
        by_player[pk] = by_player.get(pk, 0) + 1
        by_game[gk] = by_game.get(gk, 0) + 1
        out.append(c.pick if c.pick is not None else c)
        if len(out) >= limit:
            break
    return out
