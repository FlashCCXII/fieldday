#!/usr/bin/env python3
"""
Read /seed-status and say, in one word, what happened to a sport's seed.

Called from .github/workflows/weekly-refresh.yml. It lives in a file rather
than inline in the YAML because a block scalar can't contain lines at column
zero, and because this logic is worth being able to read.

Why it isn't just "running is false and error is null"
-----------------------------------------------------
That check is wrong, and quietly so. `seed_status` in main.py is a module-level
dict, so a process restart resets it to exactly {"running": false, "error":
null} - the same shape as a clean finish. Seeding six seasons of play-by-play
on a 512MB instance is a strong candidate for being OOM-killed, and when that
happens the service comes back reporting a tidy idle status while the tables
sit TRUNCATEd and empty.

That is what happened here: a football seed died mid-run, the workflow read the
reset status as success, and the failure only surfaced two runs later as "no
games" - attributed to basketball, which had nothing to do with it.

So this prefers the PERSISTED seed_runs row, and treats a status that looks
finished but has no record of ever having run as a restart, not a success.

Usage:  curl -s $APP_URL/seed-status | python3 seed_verdict.py football
Prints one of:
    RUNNING                  still going
    OK <counts>              finished, rows written
    EMPTY <tables>           finished, but wrote nothing to those tables
    FAILED <error>           the seeder reported an error
    RESTARTED                looks idle but never recorded a run - killed
    DONE_UNVERIFIED          old deploy with no seed_runs table
    UNREADABLE               response wasn't JSON (service restarting)
"""

import json
import sys


def main() -> int:
    sport = sys.argv[1] if len(sys.argv) > 1 else ""

    try:
        status = json.load(sys.stdin)
    except Exception:
        # A service mid-restart serves an error page, not JSON. Not fatal on
        # its own - the caller keeps polling.
        print("UNREADABLE")
        return 0

    if status.get("running"):
        print("RUNNING")
        return 0

    runs = [r for r in (status.get("recent_runs") or []) if r.get("sport") == sport]
    if runs:
        run = runs[0]
        state = run.get("status")
        if state == "ok":
            counts = run.get("row_counts") or {}
            # A seed that "succeeds" while writing nothing is this project's
            # signature failure - it happened for three consecutive runs when
            # DATABASE_URL pointed somewhere else. Zero rows is a failure.
            empty = sorted(k for k, v in counts.items() if v == 0)
            if empty:
                print("EMPTY " + ",".join(empty))
            else:
                print("OK " + json.dumps(counts, separators=(",", ":")))
        elif state == "failed":
            print("FAILED " + str(run.get("error")))
        else:
            print("RUNNING")
        return 0

    # No persisted row for this sport. Either the deploy predates seed_runs, or
    # the run never got far enough to record one.
    print("DONE_UNVERIFIED" if status.get("last") else "RESTARTED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
