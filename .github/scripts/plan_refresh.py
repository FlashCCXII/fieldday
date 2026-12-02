#!/usr/bin/env python3
"""
Which league jobs should this refresh run? Answered from the league registry
(backend/core/leagues.py), not from sport names hardcoded in the workflow.

The workflow's cron lines have to be static YAML - GitHub reads them before
any code runs - so they can't be generated. What CAN come from the registry
is the decision of what each trigger does. tests/test_refresh_plan.py checks
the two agree: every job cron in the registry is scheduled in the workflow,
and every job the plan can emit has a command there.

Usage (from the workflow):
    python plan_refresh.py --cron "<github.event.schedule>" [--target all|nfl|nba|nfl-injuries|results]

--target results (cron-job.org, through the evening and night): only the
leagues with games waiting on a score (backend/core/results_due.py). Nothing
waiting plans nothing, and the run ends after this step.

Writes to $GITHUB_OUTPUT (or stdout):
    jobs=nfl:results nba:results      league:job pairs, in run order
    leagues=nfl nba                   leagues touched (for verification)
    settle=true|false                 whether new results landed
"""

import argparse
import os
import sys
from datetime import date

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "backend")
sys.path.insert(0, os.path.abspath(BACKEND))

DAILY_CRON = "0 9 * * *"


def _due_now():
    from core import results_due
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        return results_due.due(db)
    finally:
        db.close()


def plan(cron=None, target=None, today=None, due=None):
    """`due`: the leagues with games waiting on a result, for target "results" (read from the database if None)."""
    from core import leagues

    today = today or date.today()
    live = leagues.live()
    jobs = []

    if target:
        if target == "results":
            waiting = _due_now() if due is None else set(due)
            jobs = [(lg.id, j.name) for lg in live for j in lg.jobs
                    if j.cadence == "daily" and j.name == "results" and lg.id in waiting]
        elif target == "all":
            jobs = [(lg.id, j.name) for lg in live for j in lg.jobs if j.cadence == "daily"]
        elif target.endswith("-injuries"):
            jobs = [(target.split("-")[0], "injuries")]
        elif leagues.is_live(target):
            jobs = [(target, j.name) for j in leagues.get(target).jobs if j.cadence == "daily"]
        else:
            raise SystemExit(f"Unknown target {target!r}")
    elif cron == DAILY_CRON:
        # Deliberately NOT gated on in_season(): an off-season league still
        # needs its daily run to pick up the new season's schedule when it's
        # published (the NBA's lands in August, two months before tip-off).
        jobs = [(lg.id, j.name) for lg in live for j in lg.jobs if j.cadence == "daily"]
    else:
        jobs = [(lg.id, j.name) for lg in live for j in lg.jobs
                if j.cadence == "cron" and j.cron == cron]

    # De-duplicate, keeping order (NFL has two injury crons with one job name).
    seen, ordered = set(), []
    for pair in jobs:
        if pair not in seen:
            seen.add(pair)
            ordered.append(pair)

    touched = []
    for league_id, _ in ordered:
        if league_id not in touched:
            touched.append(league_id)
    return {
        "jobs": [f"{lg}:{job}" for lg, job in ordered],
        "leagues": touched,
        "settle": any(job == "results" for _, job in ordered),
        "in_season": {lg.id: lg.in_season(today) for lg in live},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cron", default="")
    parser.add_argument("--target", default="")
    args = parser.parse_args()

    result = plan(cron=args.cron or None, target=args.target or None)
    if not result["jobs"] and args.target == "results":
        print("::notice::No games waiting on a result - nothing to load.")
    elif not result["jobs"]:
        print(f"::error::No jobs planned for cron={args.cron!r} target={args.target!r}")
        return 1

    lines = [
        f"jobs={' '.join(result['jobs'])}",
        f"leagues={' '.join(result['leagues'])}",
        f"settle={'true' if result['settle'] else 'false'}",
    ]
    out = os.getenv("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("in season: " + ", ".join(f"{k}={'yes' if v else 'no'}"
                                     for k, v in result["in_season"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
