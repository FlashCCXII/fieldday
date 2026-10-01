"""
Slips: bets placed together, and the slip's overall result.

The relationship is STORED, not reconstructed. Every leg of one
POST /bets/batch gets the same `slip_id`, written in the same transaction as
the legs themselves (main.track_bets_batch). Nothing groups bets after the
fact by timestamp or game - bets tracked before slip_id existed have none and
are shown as singles, which is what they are as far as the data can prove.

Slip result rule (parlay rules, as US sportsbooks settle them)
---------------------------------------------------------------
Computed from the legs' own statuses, so it is exactly as correct as they are
and moves when a leg is settled, overridden or deleted:

  1. Any leg LOST                  -> LOST, at once - even with legs still
                                      pending. A parlay can't recover.
  2. Otherwise, any leg PENDING    -> PENDING.
  3. Otherwise every leg is WON, PUSH or VOID. PUSH and VOID legs DROP OUT
     (the slip is graded as if they weren't on it), and:
       at least one WON leg left   -> WON  (a "reduced" slip: 4 legs, 1 push,
                                            graded as a 3-leg parlay)
       no WON legs, any PUSH       -> PUSH (the whole stake comes back)
       every leg VOID              -> VOID

There is no stake or price here, so "WON" means every counted leg won - not a
payout figure. `legs_counted` says how many legs it was graded on.

A slip of one leg is just that bet; its result is the leg's status.
"""
from collections import Counter
from typing import Iterable, List, Optional

WON, LOST, PUSH, VOID, PENDING = "WON", "LOST", "PUSH", "VOID", "PENDING"


def _name(status) -> str:
    return getattr(status, "value", status)


def slip_result(statuses: Iterable) -> str:
    s = [_name(x) for x in statuses]
    if not s:
        return VOID
    c = Counter(s)
    if c[LOST]:
        return LOST
    if c[PENDING]:
        return PENDING
    if c[WON]:
        return WON
    if c[PUSH]:
        return PUSH
    return VOID


def summarise(legs: List) -> dict:
    """Rule above + the counts the history screen shows beside it."""
    statuses = [_name(b.status) for b in legs]
    c = Counter(statuses)
    result = slip_result(statuses)
    dropped = c[PUSH] + c[VOID]
    return {
        "result": result,
        "legs": len(legs),
        "won": c[WON], "lost": c[LOST], "push": c[PUSH], "void": c[VOID], "pending": c[PENDING],
        # Legs the slip is graded on once settled (pushes/voids drop out).
        "legs_counted": len(legs) - dropped,
    }


def group(bets: List) -> List[dict]:
    """
    [bet, ...] (newest first) -> [{slip_id, created_at, legs, ...summary}],
    newest first. Bets without a slip_id are each their own single.
    """
    slips, order = {}, []
    for b in bets:
        key = getattr(b, "slip_id", None) or f"single-{b.id}"
        if key not in slips:
            slips[key] = []
            order.append(key)
        slips[key].append(b)
    out = []
    for key in order:
        legs = slips[key]
        created = min((x.created_at for x in legs if x.created_at), default=None)
        out.append({
            "slip_id": None if key.startswith("single-") else key,
            "created_at": created,
            "bets": legs,
            **summarise(legs),
        })
    return out
