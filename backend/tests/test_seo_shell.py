"""The HTML shell's canonical link names its own route; file-like paths that don't exist are 404s; robots and sitemap exist."""
import os
import sys
import tempfile
import types

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

import main  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


d = tempfile.mkdtemp()
with open(os.path.join(d, "index.html"), "w") as fh:
    fh.write('<html><head><link rel="canonical" href="https://www.fielddayplays.com/" /></head><body></body></html>')
main.FRONTEND_DIST = d
main._SHELL.clear()


def canonical(path):
    body = main.shell_html(path).body.decode()
    return body.split('rel="canonical" href="')[1].split('"')[0]


check("a route names itself", canonical("picks"), "https://www.fielddayplays.com/picks")
check("a deep route too", canonical("matchups/nba/401910076"), "https://www.fielddayplays.com/matchups/nba/401910076")
check("home is home", canonical(""), "https://www.fielddayplays.com/")
check("an unknown path keeps home's (the app sends it there)", canonical("wp-admin/install"), "https://www.fielddayplays.com/")
check("a hostile path can't break out of the attribute", '"><script' in main.shell_html('u/"><script>').body.decode(), False)
check("the shell is revalidated every time", main.shell_html("picks").headers.get("cache-control"), "no-cache")
check("file-like paths", [main.looks_like_a_file(p) for p in ("wp-admin/install.php", "robots.txt", "picks", "u/sam_1",
                                                              "players/nfl/00-0026498")], [True, True, False, False, False])
public = os.path.join(os.path.dirname(main.__file__), "..", "frontend", "public")
check("robots.txt and sitemap.xml ship with the build",
      (os.path.isfile(os.path.join(public, "robots.txt")), os.path.isfile(os.path.join(public, "sitemap.xml"))), (True, True))
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
