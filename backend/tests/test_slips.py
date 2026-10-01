"""Slip-level result rule (core/slips.py) - parlay rules, explicit per case."""
import os
import sys
from datetime import datetime
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.slips import group, slip_result, summarise  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


R = slip_result
check("all legs won -> WON", R(["WON", "WON", "WON"]), "WON")
check("any leg lost -> LOST", R(["WON", "LOST", "WON"]), "LOST")
check("a loss settles the slip even with legs pending", R(["LOST", "PENDING"]), "LOST")
check("nothing lost, something pending -> PENDING", R(["WON", "PENDING"]), "PENDING")
check("push drops out, rest won -> WON (reduced)", R(["WON", "PUSH", "WON"]), "WON")
check("void drops out, rest won -> WON", R(["VOID", "WON"]), "WON")
check("push + loss -> LOST", R(["PUSH", "LOST"]), "LOST")
check("every leg pushed -> PUSH (stake back)", R(["PUSH", "PUSH"]), "PUSH")
check("pushes and voids only -> PUSH", R(["PUSH", "VOID"]), "PUSH")
check("every leg void -> VOID", R(["VOID", "VOID"]), "VOID")
check("one-leg slip is the leg", [R([x]) for x in ("WON", "LOST", "PUSH", "VOID", "PENDING")],
      ["WON", "LOST", "PUSH", "VOID", "PENDING"])

leg = lambda i, st, slip=None, t=0: NS(id=i, status=st, slip_id=slip, created_at=datetime(2026, 10, 1, 12, t))  # noqa: E731
sm = summarise([leg(1, "WON"), leg(2, "PUSH"), leg(3, "WON"), leg(4, "VOID")])
check("summary: graded on the legs that remain", (sm["result"], sm["legs"], sm["legs_counted"]), ("WON", 4, 2))

bets = [leg(5, "WON", "a", 5), leg(4, "PENDING", None, 4), leg(3, "LOST", "a", 5), leg(2, "WON", "b", 1), leg(1, "WON", None, 0)]
g = group(bets)
check("grouped by stored slip_id, newest first, singles on their own",
      [(x["slip_id"], [b.id for b in x["bets"]]) for x in g],
      [("a", [5, 3]), (None, [4]), ("b", [2]), (None, [1])])
check("slip result from its legs", g[0]["result"], "LOST")

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
