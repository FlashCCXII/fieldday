"""Health check status codes and Sentry setup (launch step 2)."""
import os
import sys
import types

os.environ["DATABASE_URL"] = "sqlite://"
os.environ.pop("SENTRY_DSN", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

import main  # noqa: E402
from core import monitoring  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


client = TestClient(main.app)
r = client.get("/health")
check("database up: 200 ok", (r.status_code, r.json()), (200, {"status": "ok", "database": "ok"}))


class Broken:
    def execute(self, *_a, **_k):
        raise RuntimeError("could not connect to server at db-host.internal")


main.app.dependency_overrides[main.get_db] = lambda: Broken()
r = client.get("/health")
check("database down: 503 so the uptime monitor alerts", r.status_code, 503)
check("the error text (which can name the host) isn't echoed", "db-host" in r.text, False)
main.app.dependency_overrides.clear()

check("no SENTRY_DSN: Sentry stays off", monitoring.init(), False)
ev = {"request": {"headers": {"Authorization": "Bearer abc", "Accept": "json"}}}
monitoring._scrub(ev, None)
check("auth header stripped before sending", ev["request"]["headers"], {"Authorization": "[removed]", "Accept": "json"})

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
