#!/usr/bin/env python3
"""
Were the tracked bets placed against REAL sportsbook lines, or against the
app's own pre-filled number?

Why it matters
--------------
Nothing in this app has ever fetched a sportsbook line. Every stored line came
from one of two places:

  * the projection overlay, which PRE-FILLS the field with the projection
    rounded to the nearest half point, and lets the user edit it;
  * the projections page, which starts empty.

So a tracked bet is one of two completely different things:

  line typed from a book   -> a record of model vs market. This is the only
                              dataset that can say whether the model beats a
                              sportsbook, and it already exists.
  line left at the pre-fill -> the model betting against its own number. Close
                              to a coin flip by construction; it measures
                              nothing about edge.

The pre-fill is convenient and it is a trap for exactly this reason - the null
case is the path of least resistance.

How it tells them apart
-----------------------
It rebuilds each bet's projection AS OF the game date (walk-forward, same as
the backtest) and compares the stored line to the pre-fill that projection
would have produced. A line sitting exactly on it was almost certainly
accepted; one offset from it was typed deliberately.

This is a heuristic, and it has a known failure mode stated up front: a real
book line that happens to land on the projection's half-point is counted as a
pre-fill. That biases the "real" count DOWNWARD, so a healthy result here is
trustworthy and a weak one is worth eyeballing before acting on.

    python analysis/audit_bet_lines.py
    DATABASE_URL='postgresql://...' python analysis/audit_bet_lines.py
"""

import os
import sys
from collections import Counter

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()

from database.db_updater import SessionLocal, engine  # noqa: E402
from database.schema_migrations import run_migrations  # noqa: E402
from core.models import Bet, BetStatus, Sport  # noqa: E402
from basketball.models import Game  # noqa: E402
from basketball.projection_engine import (  # noqa: E402
    VALID_STATS as NBA_STATS, project_player_stat,
)
from football.models import NFLGame, NFLTeam  # noqa: E402
from football.projection_engine import (  # noqa: E402
    NFL_VALID_PLAYER_STATS, project_nfl_player_stat,
)

# A line within this of the pre-fill is treated as accepted rather than typed.
# Half a point is the granularity the pre-fill rounds to, so anything closer
# than a quarter is indistinguishable from it.
PREFILL_TOLERANCE = 0.25


def half_point(value):
    return round(value * 2) / 2


def classify(db, bet):
    """(kind, stored_line, prefill) for one bet, or None if not checkable."""
    prop = (bet.prop_type or "").upper()

    if bet.sport == Sport.BASKETBALL:
        if not bet.basketball_player_id or not bet.basketball_game_id:
            return None
        stat_col = NBA_STATS.get(prop)
        game = db.query(Game).filter(Game.id == bet.basketball_game_id).first()
        if not stat_col or game is None:
            return None
        opponent = (
            game.away_team_id if bet.is_home else game.home_team_id
        )
        result = project_player_stat(
            db, bet.basketball_player_id, opponent, stat_col,
            bool(bet.is_home), as_of=game.game_date,
        )
    else:
        if not bet.nfl_player_id or not bet.nfl_game_id:
            return None
        stat_col = NFL_VALID_PLAYER_STATS.get(prop)
        game = db.query(NFLGame).filter(NFLGame.id == bet.nfl_game_id).first()
        if not stat_col or game is None:
            return None
        opponent_abbr = game.away_team_abbr if bet.is_home else game.home_team_abbr
        opponent = (
            db.query(NFLTeam.id).filter(NFLTeam.team_abbr == opponent_abbr).scalar()
        )
        if opponent is None:
            return None
        result = project_nfl_player_stat(
            db, str(bet.nfl_player_id), opponent, stat_col,
            bool(bet.is_home), as_of=game.game_date,
        )

    if not result or result.get("projected") is None:
        return None

    prefill = half_point(result["projected"])
    line = float(bet.line)
    kind = "prefill" if abs(line - prefill) <= PREFILL_TOLERANCE else "typed"
    return kind, line, prefill, result["projected"]


def main():
    url = os.getenv("DATABASE_URL", "")
    print(f"Database: {url.rsplit('@', 1)[-1] if '@' in url else url}")
    try:
        run_migrations(engine)
    except Exception as exc:
        print(f"  (schema check failed: {type(exc).__name__}: {exc})")

    db = SessionLocal()
    try:
        bets = db.query(Bet).order_by(Bet.created_at).all()
        print(f"{len(bets)} tracked bet(s) total.\n")
        if not bets:
            print("Nothing to audit.")
            return 0

        kinds = Counter()
        typed = []
        skipped = 0

        for bet in bets:
            try:
                verdict = classify(db, bet)
            except Exception:
                verdict = None
            if verdict is None:
                skipped += 1
                continue
            kind, line, prefill, projected = verdict
            kinds[kind] += 1
            if kind == "typed":
                typed.append((bet, line, prefill, projected))

        checkable = kinds["typed"] + kinds["prefill"]
        print(f"{'=' * 64}\nWHERE THE LINES CAME FROM\n{'=' * 64}")
        print(f"  typed deliberately (differs from the pre-fill): {kinds['typed']}")
        print(f"  left at the pre-fill:                           {kinds['prefill']}")
        print(f"  not checkable (no game, or no history):         {skipped}")

        if typed:
            print(f"\n  The deliberately-typed ones:")
            print(f"    {'prop':<20}{'line':>8}{'pre-fill':>10}{'status':>10}")
            for bet, line, prefill, _ in typed[:20]:
                print(f"    {(bet.prop_type or '')[:19]:<20}{line:>8.1f}"
                      f"{prefill:>10.1f}{bet.status.value:>10}")
            if len(typed) > 20:
                print(f"    ... and {len(typed) - 20} more")

        # --- Does the model beat those lines? ---------------------------
        settled = [
            (b, line) for b, line, _, _ in typed
            if b.status in (BetStatus.WON, BetStatus.LOST)
        ]
        print(f"\n{'=' * 64}\nDOES THE MODEL BEAT THE TYPED LINES?\n{'=' * 64}")
        if not settled:
            print("  No settled bets with a deliberately-typed line yet.")
        else:
            won = sum(1 for b, _ in settled if b.status == BetStatus.WON)
            rate = won / len(settled) * 100
            print(f"  {won} of {len(settled)} won  ({rate:.0f}%)")
            # -110 both ways needs 52.4% to break even. Below that a positive
            # record still loses money, which is the number that matters.
            print(f"  break-even at standard -110 juice is 52.4%")
            if len(settled) < 30:
                print(f"\n  ::warning:: {len(settled)} bets is far too few to "
                      "conclude anything. At this sample a coin flip returns\n"
                      "  anywhere from 35% to 65% routinely. Treat as a "
                      "sanity check, not evidence.")

        print(f"\n{'=' * 64}\nWHAT THIS MEANS\n{'=' * 64}")
        if checkable == 0:
            print("  Nothing checkable - bets predate game linking.")
        elif kinds["typed"] == 0:
            print("  Every line matched the pre-fill. The history records the")
            print("  model betting against its own number, which says nothing")
            print("  about beating a sportsbook. An odds feed is the only way")
            print("  to answer that question.")
        elif kinds["typed"] < 30:
            print(f"  {kinds['typed']} deliberately-typed line(s) - real, but far")
            print("  too few to measure edge. An odds feed would collect more")
            print("  in one week than the history holds.")
        else:
            print(f"  {kinds['typed']} deliberately-typed lines. If those came from")
            print("  a sportsbook, this is a genuine model-vs-market record and")
            print("  worth analysing before paying for a feed.")

        print("\n  Caveat: a real book line landing exactly on the pre-fill is")
        print("  counted as a pre-fill, so the 'typed' count is a FLOOR.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
