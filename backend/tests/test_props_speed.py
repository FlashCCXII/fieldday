"""Generic player props (gamelines/props.py), 1 Dec 2026: the ladder is centred on the projection,
and a projection summary reads each thing once (same numbers, a handful of queries)."""
import os
import sys
from datetime import date, timedelta

DB = "/tmp/fieldday_props_speed.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from sqlalchemy import event  # noqa: E402

from core import request_cache  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines import props  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- the ladder -----------------------------------------------------------------------------
spec = props.market("cfb", "PASSING_YARDS")
lad = props.ladder(191.2, 2560.0, spec)
lines = [lad["start"] + i * lad["step"] for i in range(len(lad["over_pct"]))]
check("a yardage ladder is centred on the projection (was 78.5 for a 191 projection)",
      185 <= lad["fair_line"] <= 195, True)
check("realistic lines are on it, so they price without a request", (150.5 in lines, 250.5 in lines), (True, True))
i = lines.index(250.5)
check("a rung equals the single-line price",
      lad["over_pct"][i], props.as_likelihood(props.over_prob(spec, 191.2, 2560.0, 250.5))["percentage"])
small = props.ladder(2.0, 2.25, props.market("nhl", "SHOTS_ON_GOAL"))
check("small markets keep their ladder (0.5 to 7.5)", (small["start"], small["start"] + len(small["over_pct"]) - 1),
      (0.5, 7.5))
check("never more than 241 rungs", len(props.ladder(250.0, 90000.0, spec)["over_pct"]) <= 241, True)

# --- one read per request --------------------------------------------------------------------
Base.metadata.create_all(engine)
db = SessionLocal()
for t in range(1, 9):
    db.add(LeagueTeam(id=t, league="cfb", ext_id=str(t), name=f"Team {t}", abbr=f"T{t}"))
pid = 1
for t in range(1, 9):
    for pos in ("QB", "RB", "WR"):
        db.add(LeaguePlayer(id=pid, league="cfb", ext_id=str(pid), name=f"P{pid}", position=pos, team_id=t))
        pid += 1
gid = 1
start = date.today() - timedelta(days=100)
for wk in range(12):
    for a in range(1, 9, 2):
        db.add(LeagueGame(id=gid, league="cfb", ext_id=str(gid), season=2026, week=wk + 1, season_type="regular",
                          game_date=start + timedelta(days=7 * wk), home_team_id=a, away_team_id=a + 1,
                          home_score=20, away_score=17, completed=True))
        for side in (a, a + 1):
            base = (side - 1) * 3 + 1
            db.add(LeaguePlayerGameStat(league="cfb", game_id=gid, player_id=base, team_id=side, usage=30, stats={
                "passAtt": 30.0, "passCmp": 19.0, "passYds": 150.0 + 10 * side + wk, "passTD": 1.0, "passInt": 1.0,
                "rushAtt": 5.0, "rushYds": 10.0 + wk}))
            db.add(LeaguePlayerGameStat(league="cfb", game_id=gid, player_id=base + 1, team_id=side, usage=15, stats={
                "rushAtt": 14.0, "rushYds": 60.0 + side, "rec": 2.0, "recYds": 12.0}))
            db.add(LeaguePlayerGameStat(league="cfb", game_id=gid, player_id=base + 2, team_id=side, usage=5, stats={
                "rec": 5.0, "recYds": 55.0 + 2 * side}))
        gid += 1
db.commit()
db.close()

n = [0]


@event.listens_for(engine, "before_cursor_execute")
def _count(*_a, **_k):
    n[0] += 1


def summary(player_id, opp):
    s = SessionLocal()
    n[0] = 0
    out = {m: props.project(s, "cfb", player_id, m, opp) for m in props.markets_for("cfb", "QB", include_extra=True)}
    s.close()
    return out, n[0]


props.clear_caches()
first, q_cold = summary(1, 4)
again, q_warm = summary(1, 4)
check("a QB's summary (9 markets) is a handful of queries once warm", q_warm <= 6, True)
check("cold, it's still one read per kind of thing, not one per market", q_cold <= 10, True)
check("the same numbers warm and cold", again, first)
request_cache.ENABLED = False
props.clear_caches()
plain = {m: props.project(SessionLocal(), "cfb", 1, m, 4) for m in props.markets_for("cfb", "QB", include_extra=True)}
request_cache.ENABLED = True
check("the same numbers with every cache off", plain, first)
check("the opponent line is there", bool(first["PASSING_YARDS"]["defense_context"]), True)

# A backtest date is cached for good; a live table rebuilds after the hour.
calls = []
props.clear_caches()
props._shared(("t", 1), True, lambda: calls.append(1) or "x")
props._shared(("t", 1), True, lambda: calls.append(1) or "x")
check("built once inside the hour", len(calls), 1)
props._SHARED[("t", 1)] = (props._SHARED[("t", 1)][0] - props._SHARED_TTL - 1, "x")
props._shared(("t", 1), True, lambda: calls.append(1) or "x")
check("rebuilt after it", len(calls), 2)
props._SHARED[("t", 2)] = (0.0, "old")
check("an as-of entry never expires", props._shared(("t", 2), False, lambda: "new"), "old")

print(f"\n{'=' * 60}")
for name, g, w in FAIL:
    print(f"FAIL {name}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
