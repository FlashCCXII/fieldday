"""The old onrender.com address redirects to the custom domain (launch step 1)."""
import os
import sys
import types

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from core.canonical_host import redirect_target  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


T = "fielddayplays.com"
OLD = "fieldday-r253.onrender.com"
check("old host: page keeps its path and query",
      redirect_target(OLD, "GET", "/picks", "sport=nfl&day=sun", T), "https://fielddayplays.com/picks?sport=nfl&day=sun")
check("old host with a port", redirect_target(OLD + ":443", "HEAD", "/", "", T), "https://fielddayplays.com/")
check("health check is never redirected", redirect_target(OLD, "GET", "/health", "", T), None)
check("POST isn't redirected (would become a GET)", redirect_target(OLD, "POST", "/bets", "", T), None)
check("the custom domain itself is served", redirect_target(T, "GET", "/", "", T), None)
check("localhost is served", redirect_target("localhost:8000", "GET", "/", "", T), None)
check("unset CANONICAL_HOST changes nothing", redirect_target(OLD, "GET", "/", "", ""), None)

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
