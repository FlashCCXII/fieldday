"""odds/client.py retries a connection error, a timeout or a 5xx (not a 429: that's the quota)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402

from odds.client import BudgetExhausted, OddsClient  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body if body is not None else []
        self.headers = {"x-requests-remaining": "100", "x-requests-last": "0"}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class Session:
    def __init__(self, script):
        self.script, self.calls = list(script), 0

    def get(self, *a, **k):
        self.calls += 1
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def client(script):
    c = OddsClient(key="k", session=Session(script))
    c.slept = []
    c.sleep = c.slept.append
    return c


c = client([requests.ConnectionError("reset"), Resp(503), Resp(200, [{"id": "e1"}])])
check("a dropped connection and a 503, then the answer", (c.events("basketball_nba"), c.session.calls, c.slept),
      ([{"id": "e1"}], 3, [2, 5]))
c = client([Resp(500), Resp(502), Resp(500)])
try:
    c.events("x")
    raised = False
except requests.HTTPError:
    raised = True
check("three 5xx: gives up with the error", (raised, c.session.calls), (True, 3))
c = client([requests.Timeout("slow")] * 3)
try:
    c.events("x")
    raised = None
except requests.Timeout:
    raised = "timeout"
check("three timeouts: gives up", (raised, c.session.calls), ("timeout", 3))
c = client([Resp(429)])
try:
    c.events("x")
    raised = None
except BudgetExhausted:
    raised = "budget"
check("a 429 isn't retried (it's the quota)", (raised, c.session.calls, c.slept), ("budget", 1, []))
c = client([Resp(200, [])])
check("a good answer is one call", (c.events("x"), c.session.calls), ([], 1))
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
