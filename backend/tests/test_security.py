"""Security pass (Oct 2026): headers + CSP, body-size cap, rate limits, client-IP parsing, input length caps."""
import os
import sys
import tempfile
import types

DB = "/tmp/fieldday_security.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import HTMLResponse, Response  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from core import security  # noqa: E402
from core.schemas import BetCreate  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


INDEX = '<html><head><script>console.log("theme")</script><script type="module" src="/assets/x.js"></script></head></html>'
idx = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False)
idx.write(INDEX)
idx.close()

app = FastAPI()


@app.get("/")
def home():
    return HTMLResponse(INDEX)


@app.get("/api")
def api():
    return {"ok": True}


@app.get("/pic")
def pic():
    return Response(b"x", media_type="image/png", headers={"X-Frame-Options": "SAMEORIGIN"})


@app.post("/echo")
async def echo(request: Request):
    return {"n": len(await request.body())}


@app.post("/slips/generate")
def gen():
    return {"ok": True}


@app.post("/billing/webhook")
def hook():
    return {"ok": True}


security.install(app, idx.name)
os.environ["RATE_LIMIT_IN_TESTS"] = "1"
c = TestClient(app, base_url="https://www.fielddayplays.com")

# --- headers ---------------------------------------------------------------------------------------
h = c.get("/").headers
check("HTML gets a CSP", "default-src 'self'" in h.get("content-security-policy", ""), True)
check("CSP allows the inline theme script by hash only (no unsafe-inline scripts)",
      ("'sha256-" in h["content-security-policy"], "script-src 'self' 'unsafe-inline'" in h["content-security-policy"]), (True, False))
check("no framing, nosniff, HSTS on https, popup-safe COOP",
      (h["x-frame-options"], h["x-content-type-options"], "max-age=31536000" in h["strict-transport-security"],
       h["cross-origin-opener-policy"]), ("DENY", "nosniff", True, "same-origin-allow-popups"))
j = c.get("/api").headers
check("JSON gets the base headers but no CSP", ("x-content-type-options" in j, "content-security-policy" in j), (True, False))
check("a handler's own header wins", c.get("/pic").headers["x-frame-options"], "SAMEORIGIN")
os.environ["CSP_MODE"] = "report"
security.SecurityMiddleware  # noqa: B018
check("CSP_MODE=report -> Report-Only header", "content-security-policy-report-only" in c.get("/").headers, True)
os.environ.pop("CSP_MODE")
check("no HSTS over plain http", "strict-transport-security" in TestClient(app).get("/api").headers, False)

# --- body size -------------------------------------------------------------------------------------
check("normal body ok", c.post("/echo", content=b"a" * 1000).json(), {"n": 1000})
check("over 1 MB -> 413", c.post("/echo", content=b"a" * 1_100_000).status_code, 413)

# --- rate limits -----------------------------------------------------------------------------------
codes = [c.post("/slips/generate", headers={"cf-connecting-ip": "1.1.1.1"}).status_code for _ in range(22)]
check("sensitive bucket: 20/min then 429", (codes[:20].count(200), codes[20:]), (20, [429, 429]))
r = c.post("/slips/generate", headers={"cf-connecting-ip": "1.1.1.1"})
check("429 carries Retry-After", ("retry-after" in r.headers, int(r.headers.get("retry-after", 0)) > 0), (True, True))
check("another IP is unaffected", c.post("/slips/generate", headers={"cf-connecting-ip": "2.2.2.2"}).status_code, 200)
check("the Stripe webhook is never limited",
      {c.post("/billing/webhook", headers={"cf-connecting-ip": "1.1.1.1"}).status_code for _ in range(30)}, {200})

t = [0.0]
lim = security.RateLimiter({"read": 2}, window=60, clock=lambda: t[0])
seq = [lim.check("ip", "read") for _ in range(3)]
t[0] = 61
check("window slides: blocked, then allowed again after 60s", (seq[2] is not None, lim.check("ip", "read")), (True, None))

# --- client ip -------------------------------------------------------------------------------------
sc = lambda hs: {"headers": [(k.encode(), v.encode()) for k, v in hs], "client": ("10.0.0.1", 1)}  # noqa: E731
check("Cloudflare header wins", security.client_ip(sc([("cf-connecting-ip", "9.9.9.9"), ("x-forwarded-for", "6.6.6.6")])), "9.9.9.9")
check("XFF: the LAST hop (proxy-added), never the client-written first",
      security.client_ip(sc([("x-forwarded-for", "6.6.6.6, 5.5.5.5")])), "5.5.5.5")
check("no headers -> socket", security.client_ip(sc([])), "10.0.0.1")
check("static files aren't limited", (security.bucket_for("GET", "/assets/index-abc.js"), security.bucket_for("GET", "/favicon.svg")), (None, None))
check("expensive reads have their own, tighter bucket",
      [security.bucket_for("GET", p) for p in ("/top-picks", "/leagues/nba/games/12", "/leagues/epl/players/5/summary",
                                               "/projections/summary", "/nfl/projections/summary/team",
                                               "/team-projections/summary", "/history/week")], ["heavy"] * 7)
check("...and cheap ones don't count against it",
      [security.bucket_for("GET", p) for p in ("/hub/top-picks", "/leagues/nba/schedule", "/history/weeks", "/leagues")],
      ["read"] * 4)
check("the heavy limit sits between writes and reads", security.LIMITS["write"] < security.LIMITS["heavy"] < security.LIMITS["read"],
      True)

# --- input caps ------------------------------------------------------------------------------------
base = {"sport": "BASKETBALL", "prop_type": "PTS", "line": 20.5, "direction": "OVER", "is_home": True, "opponent_team_id": 1}
try:
    BetCreate(**{**base, "subject_ref": "x" * 5000})
    check("a 5,000-char field is refused", False, True)
except ValidationError:
    check("a 5,000-char field is refused", True, True)
check("a normal pick still validates", BetCreate(**base).prop_type, "PTS")

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
