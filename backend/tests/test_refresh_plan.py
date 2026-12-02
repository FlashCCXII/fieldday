"""
The refresh workflow and the league registry must agree.

The workflow's cron lines are static YAML (GitHub reads them before any code
runs), and the Reseed step maps league:job pairs to commands. The registry
decides what each trigger runs. If they drift, a new league's job is planned
but never scheduled, or scheduled with no command - and a daily job that
quietly does nothing is this project's signature failure.
"""
import os
import re
import sys
import types
from datetime import date

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(ROOT, ".github", "scripts"))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from plan_refresh import DAILY_CRON, plan  # noqa: E402
from core import leagues  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


WORKFLOW = open(os.path.join(ROOT, ".github", "workflows", "weekly-refresh.yml")).read()
scheduled = set(re.findall(r'-\s*cron:\s*"([^"]+)"', WORKFLOW))
commands = set(re.findall(r"^\s*([a-z]+:[a-z]+)\)", WORKFLOW, flags=re.M))
targets = re.search(r"options:\s*\[(all[^\]]*)\]", WORKFLOW).group(1)
targets = [t.strip() for t in targets.split(",")]

print("--- plans ---")
daily = plan(cron=DAILY_CRON, today=date(2026, 9, 22))
check("daily runs every live league's results", daily["jobs"],
      ["nfl:results", "cfb:results", "nba:results", "wnba:results", "mlb:results", "nhl:results", "epl:results"])
check("daily settles bets", daily["settle"], True)
check("daily isn't gated on season (NBA off-season still runs)", "nba:results" in daily["jobs"], True)
inj = plan(cron="0 22 * * 3,4,5,6")
check("the injury cron runs NFL injuries only", (inj["jobs"], inj["settle"]), (["nfl:injuries"], False))
check("Sunday injury cron too", plan(cron="0 15 * * 0")["jobs"], ["nfl:injuries"])
check("manual 'all' matches daily", plan(target="all")["jobs"], daily["jobs"])
check("manual single league", plan(target="nba")["jobs"], ["nba:results"])
check("planned leagues never run", any(j.split(":")[0] in ("worldcup", "euro")
                                       for j in daily["jobs"]), False)
EVERY = {lg.id for lg in leagues.live()}
check("results: only the leagues with games waiting", plan(target="results", due={"nba", "epl"})["jobs"],
      ["nba:results", "epl:results"])
check("results: nothing waiting plans nothing (the run stops after planning)",
      plan(target="results", due=set())["jobs"], [])
check("results settles picks", plan(target="results", due={"nhl"})["settle"], True)

print("--- workflow <-> registry ---")
registry_crons = {j.cron for lg in leagues.live() for j in lg.jobs if j.cadence == "cron"}
check("every registry cron is scheduled in the workflow",
      sorted((registry_crons | {DAILY_CRON}) - scheduled), [])
check("every workflow cron plans at least one job",
      [c for c in scheduled if not plan(cron=c)["jobs"]], [])
all_jobs = {j for c in scheduled for j in plan(cron=c)["jobs"]}
all_jobs |= {j for t in targets for j in plan(target=t, due=EVERY)["jobs"]}
check("every job the plan can emit has a command", sorted(all_jobs - commands), [])
check("every manual target is plannable", [t for t in targets if not plan(target=t, due=EVERY)["jobs"]], [])
check("results is a manual target (cron-job.org dispatches it)", "results" in targets, True)

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
