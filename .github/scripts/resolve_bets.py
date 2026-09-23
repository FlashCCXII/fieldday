#!/usr/bin/env python3
"""
Settle every user's pending bets against the box scores that just landed.

Run from the workflow immediately after seeding, against the same DATABASE_URL.
That timing is the whole point: the seed is the moment finished games acquire
scores, so it is the moment a pending bet becomes decidable.

Why this exists as a script rather than a call to POST /bets/resolve
-------------------------------------------------------------------
That endpoint is scoped to `current_user` and sits behind Firebase auth, so it
can only ever settle the bets of whoever clicked the button. There is no user
session in a cron job, and minting a service token to impersonate every user in
turn would be a considerably worse idea than talking to the database the
seeder already has credentials for.

The settlement logic itself is NOT duplicated here. It imports the same
`resolve_bet` / `apply_verdict` the API uses, so the button and the sweep can
never disagree about what a bet is worth.

Exit code
---------
Zero unless something is actually broken. A bet that cannot be settled yet is
the normal state of most bets - a fixture that hasn't kicked off is not a
failure, and failing the workflow on it would train everyone to ignore a red
run. A database or import error does exit non-zero, because that means the
sweep did not happen at all.

Usage:  python resolve_bets.py [--dry-run]
"""

import os
import sys

# The backend package, so this imports the same resolver the API serves.
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "backend"))


def main() -> int:
    dry_run = "--dry-run" in sys.argv

    url = os.getenv("DATABASE_URL")
    if not url:
        print("::error::DATABASE_URL is not set - nothing to resolve against.")
        return 1
    print(f"Resolving against: {url.rsplit('@', 1)[-1]}")

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from core.bet_linking import link_after_the_fact
    from core.bet_resolution import apply_verdict, auto_resolvable, resolve_bet
    from core.models import Bet, BetStatus

    engine = create_engine(url)
    db = sessionmaker(bind=engine)()

    try:
        pending = db.query(Bet).filter(Bet.status == BetStatus.PENDING).all()
        print(f"{len(pending)} pending bet(s) to check.")

        settled, needs_manual, linked = [], [], []
        for bet in pending:
            # Bets tracked without a game (the Projections page, before
            # placement-time linking existed) are matched to the next meeting
            # of the two sides after they were placed - otherwise they could
            # never settle. See backend/core/bet_linking.py.
            if link_after_the_fact(db, bet):
                linked.append(bet)
            verdict = resolve_bet(db, bet)
            if verdict.settled:
                if not dry_run:
                    apply_verdict(bet, verdict)
                settled.append((bet, verdict))
            elif not auto_resolvable(bet, has_game=_has_game(bet)):
                # Will never settle on its own, so it needs a human. Counted
                # separately from "the game hasn't finished" - one of these is
                # waiting for time to pass and the other is waiting for
                # someone to notice.
                needs_manual.append(bet)

        if (settled or linked) and not dry_run:
            db.commit()
        elif dry_run:
            db.rollback()

        for bet in linked:
            game = bet.game_ref or bet.nfl_game_id or bet.basketball_game_id
            print(f"  linked #{bet.id} {bet.prop_type} -> game {game} (inferred from placement date)")

        for bet, verdict in settled:
            print(f"  #{bet.id} {bet.prop_type} {bet.line:g} "
                  f"-> {verdict.status.value}  ({verdict.reason})")

        verb = "would settle" if dry_run else "settled"
        print(f"\n{verb} {len(settled)}, "
              f"{len(pending) - len(settled)} still pending.")

        if needs_manual:
            # A warning, not a failure. These are correct rows in a state the
            # code cannot resolve; the user has to confirm them in the UI.
            print(f"::warning::{len(needs_manual)} bet(s) can't be settled "
                  f"automatically and need confirming by hand.")
            for bet in needs_manual[:10]:
                print(f"  manual: #{bet.id} {bet.prop_type} {bet.line:g}")

        _summarise(len(pending), len(settled), len(needs_manual), dry_run)
        return 0
    finally:
        db.close()


def _has_game(bet) -> bool:
    # game_ref is the league-generic link (core/models.py); the legacy
    # columns cover rows the backfill hasn't reached.
    return (bet.game_ref is not None or bet.basketball_game_id is not None
            or bet.nfl_game_id is not None)


def _summarise(checked: int, settled: int, manual: int, dry_run: bool) -> None:
    path = os.getenv("GITHUB_STEP_SUMMARY")
    if not path:
        return
    with open(path, "a") as fh:
        fh.write("\n### Bet resolution\n\n| | |\n|---|---|\n")
        fh.write(f"| Checked | {checked} |\n")
        fh.write(f"| Settled | {settled}{' (dry run)' if dry_run else ''} |\n")
        fh.write(f"| Needs manual confirmation | {manual} |\n")


if __name__ == "__main__":
    sys.exit(main())
