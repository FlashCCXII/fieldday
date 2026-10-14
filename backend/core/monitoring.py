"""
Error reporting (launch step 2). Sends unhandled exceptions to Sentry when
SENTRY_DSN is set on Render; without it, nothing is loaded or sent.

No personal data: request bodies, cookies, auth headers and user IPs are
not attached (send_default_pii=False), and Authorization headers are
stripped again in before_send in case an integration adds them.
"""
import os

SAMPLE_RATE = 0.05   # performance traces: 1 request in 20 keeps the free quota


def _scrub(event, _hint):
    headers = (event.get("request") or {}).get("headers") or {}
    for key in list(headers):
        if key.lower() in ("authorization", "cookie", "x-api-key"):
            headers[key] = "[removed]"
    return event


def init() -> bool:
    dsn = (os.getenv("SENTRY_DSN") or "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        print("⚠️  SENTRY_DSN is set but sentry-sdk isn't installed; errors won't be reported.")
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=os.getenv("SENTRY_ENVIRONMENT", "production"),
        release=os.getenv("RENDER_GIT_COMMIT") or None,
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", SAMPLE_RATE)),
        send_default_pii=False,
        before_send=_scrub,
    )
    return True
