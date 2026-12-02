"""The interactive API docs are off on Render (production) and on locally."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROBE = ("import sys, types; sys.path.insert(0, '.'); sys.modules.setdefault('nfl_data_py', types.ModuleType('nfl_data_py'));"
         "import main; from fastapi.testclient import TestClient; c = TestClient(main.app);"
         "print(c.get('/docs').status_code, c.get('/openapi.json').status_code)")
PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def statuses(extra_env):
    env = {k: v for k, v in os.environ.items() if k not in ("RENDER", "API_DOCS")}
    env.update({"DATABASE_URL": "sqlite://", "AVAILABILITY_POLL": "0", **extra_env})
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=HERE, env=env, capture_output=True, text=True).stdout
    return out.strip().splitlines()[-1] if out.strip() else out


check("production (RENDER set): no docs, no schema", statuses({"RENDER": "true"}), "404 404")
check("locally: docs on", statuses({}), "200 200")
check("API_DOCS=1 turns them on in production", statuses({"RENDER": "true", "API_DOCS": "1"}), "200 200")
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
