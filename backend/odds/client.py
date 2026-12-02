"""
Minimal The Odds API v4 client. Two calls:

  GET /v4/sports/{sport}/events                    free (no credits)
  GET /v4/sports/{sport}/events/{id}/odds          costs [markets returned] x [regions]

Every response carries x-requests-remaining / -used / -last; the client keeps
the latest so the fetcher can stop before the monthly quota runs out.
"""
import os
import time
from typing import List, Optional

import requests

BASE_URL = "https://api.the-odds-api.com"
# Seconds before the 2nd and 3rd tries. Only a connection error, a timeout or a 5xx is retried:
# a run used to lose that league's lines until the next one (Dec 2026 audit). A 429 isn't retried -
# it's the monthly quota running out, which a retry can't fix.
RETRY_WAITS = (2, 5)


class BudgetExhausted(RuntimeError):
    pass


class OddsClient:
    def __init__(self, key: Optional[str] = None, session=None, timeout: int = 30):
        self.key = (key or os.getenv("ODDS_API_KEY") or "").strip()
        if not self.key:
            raise RuntimeError("ODDS_API_KEY is not set.")
        self.session = session or requests.Session()
        self.timeout = timeout
        self.remaining: Optional[int] = None
        self.used: Optional[int] = None
        self.spent_this_run = 0
        self.sleep = time.sleep

    def _get(self, path: str, **params):
        params["apiKey"] = self.key
        for wait in (*RETRY_WAITS, None):
            try:
                r = self.session.get(BASE_URL + path, params=params, timeout=self.timeout)
            except (requests.ConnectionError, requests.Timeout):
                if wait is None:
                    raise
                self.sleep(wait)
                continue
            if r.status_code >= 500 and wait is not None:
                self.sleep(wait)
                continue
            break
        h = getattr(r, "headers", {}) or {}
        for attr, header in (("remaining", "x-requests-remaining"), ("used", "x-requests-used")):
            if h.get(header) is not None:
                try:
                    setattr(self, attr, int(float(h[header])))
                except ValueError:
                    pass
        if h.get("x-requests-last") is not None:
            try:
                self.spent_this_run += int(float(h["x-requests-last"]))
            except ValueError:
                pass
        if r.status_code == 429:
            raise BudgetExhausted("Odds API: quota exhausted or rate limited (429).")
        if r.status_code == 401:
            raise RuntimeError("Odds API rejected the key (401) - check the ODDS_API_KEY secret.")
        r.raise_for_status()
        return r.json()

    def events(self, sport: str) -> List[dict]:
        return self._get(f"/v4/sports/{sport}/events", dateFormat="iso")

    def odds(self, sport: str, markets, regions) -> List[dict]:
        """Featured markets for EVERY upcoming game in one call:
        cost = [markets returned] x [regions] - 2 credits for spreads+totals, US."""
        return self._get(f"/v4/sports/{sport}/odds", markets=",".join(markets),
                         regions=",".join(regions), oddsFormat="american", dateFormat="iso")

    def event_odds(self, sport: str, event_id: str, markets, regions) -> dict:
        return self._get(f"/v4/sports/{sport}/events/{event_id}/odds",
                         markets=",".join(markets), regions=",".join(regions),
                         oddsFormat="american", dateFormat="iso")


# Markets posted as Yes / No with no `point` (soccer's anytime goalscorer).
YES_NO_MARKETS = {"player_goal_scorer_anytime"}


def parse_props(event_odds: dict):
    """
    Event odds -> [(book, odds_market, player_name, line, over_price, under_price)].

    Player props: outcomes are named Over / Under, `description` is the
    player, `point` the line. A player/market missing either side keeps what
    it has (DFS sometimes posts one side).
    """
    out = {}
    for bm in event_odds.get("bookmakers") or []:
        book = bm.get("key")
        for m in bm.get("markets") or []:
            mkey = m.get("key")
            for o in m.get("outcomes") or []:
                side = (o.get("name") or "").lower()
                player, point = o.get("description"), o.get("point")
                if mkey in YES_NO_MARKETS and point is None and side in ("yes", "no"):
                    # "Anytime goalscorer" is Yes/No with no line: Yes = over 0.5 goals.
                    side, point = ("over" if side == "yes" else "under"), 0.5
                if not player or point is None or side not in ("over", "under"):
                    continue
                k = (book, mkey, player)
                rec = out.setdefault(k, {"line": float(point), "over": None, "under": None})
                if side == "over":
                    rec["line"] = float(point)      # the Over's point is the line
                rec[side] = o.get("price")
    return [(b, m, p, r["line"], r["over"], r["under"]) for (b, m, p), r in out.items()]


def consensus_game_line(event: dict):
    """
    (home_margin, total) as the MEDIAN across books, or (None, None).

    spreads outcomes are per team with a handicap `point`: the home team at
    -7 is favoured by 7, so home margin = -point. totals: the Over's point.
    """
    import statistics
    home = event.get("home_team")
    margins, totals = [], []
    for bm in event.get("bookmakers") or []:
        for m in bm.get("markets") or []:
            for o in m.get("outcomes") or []:
                if m.get("key") == "spreads" and o.get("name") == home and o.get("point") is not None:
                    margins.append(-float(o["point"]))
                elif m.get("key") == "totals" and (o.get("name") or "").lower() == "over" and o.get("point") is not None:
                    totals.append(float(o["point"]))
    med = lambda xs: round(statistics.median(xs) * 2) / 2 if xs else None  # noqa: E731
    return med(margins), med(totals)
