"""
Send visitors on the old Render address to the site's own domain.

Set CANONICAL_HOST (e.g. "www.fielddayplays.com") on Render once the custom
domain is live. Then a GET/HEAD to fieldday-r253.onrender.com is answered
with a 301 to the same path and query on https://<CANONICAL_HOST>. Unset,
nothing changes.

Only *.onrender.com hosts are redirected: localhost, tests and the custom
domain itself pass straight through. /health is never redirected, so
Render's own health check keeps working. Other methods (POST, PATCH, ...)
aren't redirected either - a 301 would turn them into GETs.
"""
import os

from starlette.responses import RedirectResponse

OLD_HOST_SUFFIX = ".onrender.com"
EXEMPT_PATHS = {"/health"}


def canonical_host() -> str:
    return (os.getenv("CANONICAL_HOST") or "").strip().lower().rstrip("/")


def redirect_target(host: str, method: str, path: str, query: str, target: str):
    """The URL to send this request to, or None to serve it here."""
    host = (host or "").split(":")[0].lower()
    if not target or host == target or not host.endswith(OLD_HOST_SUFFIX):
        return None
    if method not in ("GET", "HEAD") or path in EXEMPT_PATHS:
        return None
    return f"https://{target}{path}" + (f"?{query}" if query else "")


def install(app):
    @app.middleware("http")
    async def _canonical_host(request, call_next):
        url = redirect_target(request.headers.get("host", ""), request.method,
                              request.url.path, request.url.query, canonical_host())
        if url:
            return RedirectResponse(url, status_code=301)
        return await call_next(request)
