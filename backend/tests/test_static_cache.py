"""Build files are cached a year (their names are content hashes); the HTML shell is always revalidated."""
import os
import sys
import tempfile
import types

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


d = tempfile.mkdtemp()
with open(os.path.join(d, "index-AbC123.js"), "w") as fh:
    fh.write("console.log(1)")
app = FastAPI()
app.mount("/assets", main._HashedAssets(directory=d), name="assets")
r = TestClient(app).get("/assets/index-AbC123.js")
check("a build file is cached a year, immutable", (r.status_code, r.headers.get("cache-control")),
      (200, "public, max-age=31536000, immutable"))
check("a missing build file is still a 404", TestClient(app).get("/assets/nope.js").status_code, 404)
check("the HTML shell is revalidated every time", main.SHELL_HEADERS, {"Cache-Control": "no-cache"})
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
