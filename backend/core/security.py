"""
Request-level protections (Oct 2026 security pass). install(app) adds, in order:

1. BODY SIZE CAP - any request body over MAX_BODY_BYTES (default 1 MB) gets
   413 before a handler reads it. The largest real payload is a profile
   picture (~400 KB as base64). Counted while streaming, so a missing or
   lying Content-Length doesn't get around it.

2. RATE LIMITS - per client IP, sliding 60-second window, in memory (one
   Render instance, so one memory). Generous enough that nobody browsing
   notices; tight enough that a script hammering us gets 429 + Retry-After.
       money/generation  POST /billing/*, /slips/generate     20 / min
       other writes      POST/PUT/PATCH/DELETE                90 / min
       expensive reads   GET Top Picks, projection summaries 120 / min
                         and game pages (HEAVY_READS): a cache miss is
                         seconds of work in the one heavy slot (core/heavy.py)
       reads             GET                                 600 / min
   Never limited: the Stripe webhook (Stripe retries; it's signature-checked),
   /health, and static files (/assets/..., /brand/..., anything with a file
   extension). RATE_LIMIT_OFF=1 turns it off.
   The client IP comes from CF-Connecting-IP / True-Client-IP (set by the
   Cloudflare edge in front of Render, which overwrites any client-sent
   value), else the LAST X-Forwarded-For hop (the one our proxy added), else
   the socket. Never the first XFF entry - a client can write that.

3. SECURITY HEADERS on every response (a handler's own header wins, e.g. the
   stricter CSP on /avatars):
       Content-Security-Policy   HTML pages only; see csp() below
       Strict-Transport-Security HTTPS only, 1 year
       X-Content-Type-Options    nosniff
       X-Frame-Options           DENY  (+ frame-ancestors 'none' in the CSP)
       Referrer-Policy           strict-origin-when-cross-origin
       Permissions-Policy        camera/mic/geolocation/payment off
       Cross-Origin-Opener-Policy same-origin-allow-popups  (Google sign-in
                                 uses a popup; plain same-origin breaks it)
   CSP_MODE: "enforce" (default) | "report" (Report-Only: violations show in
   the browser console, nothing blocked) | "off". If sign-in or checkout ever
   breaks after a frontend change, set CSP_MODE=report on Render, then fix.
"""
import base64
import hashlib
import os
import re
import time
from collections import deque

from starlette.responses import JSONResponse

MAX_BODY_BYTES = 1_000_000
WINDOW = 60.0
LIMITS = {"sensitive": 20, "write": 90, "heavy": 120, "read": 600}
SENSITIVE_PREFIXES = ("/billing/checkout", "/billing/portal", "/billing/sync", "/slips/generate")
EXEMPT_PATHS = {"/billing/webhook", "/health"}
HEAVY_READS = re.compile(r"^/(top-picks|projections/summary|team-projections/summary|nfl/projections/summary"
                         r"|history/week$|leagues/[^/]+/(games/[^/]+$|players/[^/]+/summary))")
_MAX_KEYS = 50_000


# --- client ip ----------------------------------------------------------------

def client_ip(scope) -> str:
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
    for h in ("cf-connecting-ip", "true-client-ip"):
        if headers.get(h):
            return headers[h].strip()
    xff = headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[-1].strip()
    client = scope.get("client")
    return client[0] if client else "unknown"


# --- rate limiting ------------------------------------------------------------

def bucket_for(method: str, path: str):
    if path in EXEMPT_PATHS or path.startswith(("/assets/", "/brand/")) or re.search(r"\.[a-z0-9]{2,5}$", path):
        return None
    if method in ("POST", "PUT", "PATCH", "DELETE"):
        return "sensitive" if path.startswith(SENSITIVE_PREFIXES) else "write"
    if method in ("GET", "HEAD"):
        return "heavy" if HEAVY_READS.match(path) else "read"
    return None


class RateLimiter:
    def __init__(self, limits=None, window=WINDOW, clock=time.monotonic):
        self.limits, self.window, self.clock = dict(limits or LIMITS), window, clock
        self.hits = {}

    def check(self, key: str, bucket: str):
        """None if allowed, else seconds until the next request would be."""
        now = self.clock()
        q = self.hits.get((key, bucket))
        if q is None:
            if len(self.hits) >= _MAX_KEYS:
                self._prune(now)
            q = self.hits[(key, bucket)] = deque()
        while q and now - q[0] >= self.window:
            q.popleft()
        if len(q) >= self.limits[bucket]:
            return max(1, int(self.window - (now - q[0])) + 1)
        q.append(now)
        return None

    def _prune(self, now):
        for k in [k for k, q in self.hits.items() if not q or now - q[-1] >= self.window]:
            del self.hits[k]


# --- headers ------------------------------------------------------------------

def _inline_script_hashes(index_html: str):
    out = []
    for body in re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", index_html, flags=re.S):
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        out.append(f"'sha256-{digest}'")
    return out


def csp(index_html: str = "") -> str:
    scripts = " ".join(["'self'", *_inline_script_hashes(index_html), "https://apis.google.com"])
    return "; ".join([
        "default-src 'self'",
        f"script-src {scripts} https://www.gstatic.com",
        # Inline <style> in index.html (pre-JS splash) and React style props.
        "style-src 'self' 'unsafe-inline'",
        # Player headshots come from league CDNs; data:/blob: for avatar previews.
        "img-src 'self' data: blob: https:",
        "font-src 'self' data:",
        # Firebase Auth talks to Google APIs; Sentry isn't used in the browser.
        "connect-src 'self' https://*.googleapis.com https://apis.google.com https://*.firebaseio.com",
        # Firebase's sign-in helper iframe lives on the auth domain.
        "frame-src 'self' https://*.firebaseapp.com https://*.web.app https://accounts.google.com https://apis.google.com",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ])


BASE_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "cross-origin-opener-policy": "same-origin-allow-popups",
}


def _is_https(scope, headers: dict) -> bool:
    return scope.get("scheme") == "https" or headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"


# --- the middleware (plain ASGI: streams, no BaseHTTPMiddleware buffering) -----

class SecurityMiddleware:
    def __init__(self, app, index_html_path=None, limiter=None):
        self.app = app
        self.limiter = limiter or RateLimiter()
        self._index_path = index_html_path
        self._csp = None

    def _policy(self):
        if self._csp is None:
            html = ""
            if self._index_path and os.path.isfile(self._index_path):
                with open(self._index_path, encoding="utf-8") as fh:
                    html = fh.read()
            self._csp = csp(html)
        return self._csp

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        method, path = scope["method"], scope.get("path", "")

        # 2. rate limit (before any work)
        bucket = bucket_for(method, path)
        is_test = (scope.get("client") or ("",))[0] == "testclient" and not os.getenv("RATE_LIMIT_IN_TESTS")
        if bucket and not is_test and os.getenv("RATE_LIMIT_OFF") not in ("1", "true", "yes"):
            wait = self.limiter.check(client_ip(scope), bucket)
            if wait is not None:
                resp = JSONResponse({"detail": "Too many requests. Slow down and try again in a minute."},
                                    status_code=429, headers={"Retry-After": str(wait)})
                return await resp(scope, receive, self._wrap_send(scope, send))

        # 1. body size cap
        req_headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        limit = int(os.getenv("MAX_BODY_BYTES") or MAX_BODY_BYTES)
        try:
            declared = int(req_headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > limit:
            resp = JSONResponse({"detail": "Request too large."}, status_code=413)
            return await resp(scope, receive, self._wrap_send(scope, send))
        seen = 0

        async def counted_receive():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body") or b"")
                if seen > limit:
                    raise _TooLarge()
            return msg

        try:
            await self.app(scope, counted_receive, self._wrap_send(scope, send))
        except _TooLarge:
            resp = JSONResponse({"detail": "Request too large."}, status_code=413)
            await resp(scope, receive, self._wrap_send(scope, send))

    def _wrap_send(self, scope, send):
        req_headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        https = _is_https(scope, req_headers)
        path = scope.get("path", "")

        async def wrapped(msg):
            if msg["type"] == "http.response.start":
                headers = list(msg.get("headers") or [])
                have = {k.decode("latin-1").lower() for k, _ in headers}
                add = dict(BASE_HEADERS)
                if https:
                    add["strict-transport-security"] = "max-age=31536000; includeSubDomains"
                ctype = next((v.decode("latin-1") for k, v in headers if k.decode("latin-1").lower() == "content-type"), "")
                mode = (os.getenv("CSP_MODE") or "enforce").lower()
                if ctype.startswith("text/html") and mode != "off" and not path.startswith(("/docs", "/redoc")):
                    name = "content-security-policy-report-only" if mode == "report" else "content-security-policy"
                    add[name] = self._policy()
                for k, v in add.items():
                    if k not in have:
                        headers.append((k.encode("latin-1"), v.encode("latin-1")))
                msg = {**msg, "headers": headers}
            await send(msg)
        return wrapped


class _TooLarge(Exception):
    pass


def install(app, index_html_path=None):
    app.add_middleware(SecurityMiddleware, index_html_path=index_html_path)
