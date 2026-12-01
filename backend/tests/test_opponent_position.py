"""Opponent by position, NFL-style (gamelines/props.py): the V1 factor, the context line, and V0 staying live."""
import os
import sys
from datetime import date, timedelta

DB = "/tmp/fieldday_opp_pos.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines import props  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


check("buckets", [props.pos_bucket("nhl", p, "skater") for p in ("C", "L", "D", "G")], ["F", "F", "D", "G"])
check("WNBA / soccer / CFB / MLB buckets",
      (props.pos_bucket("wnba", "F", "player"), props.pos_bucket("epl", "M", "outfield"),
       props.pos_bucket("cfb", "RB", "rusher"), props.pos_bucket("mlb", "SS", "batter")), ("F", "M", "RB", "batter"))

Base.metadata.create_all(engine)
db = SessionLocal()
TEAMS = ["AAA", "BBB", "CCC", "DDD", "EEE"]
for i, t in enumerate(TEAMS, start=1):
    db.add(LeagueTeam(id=i, league="nhl", ext_id=str(i), name=t, abbr=t))
pid = 100
players = {}
for tid in range(1, 6):
    for pos in ("C", "D"):
        db.add(LeaguePlayer(id=pid, league="nhl", ext_id=str(pid), name=f"{TEAMS[tid - 1]} {pos}", position=pos, team_id=tid))
        players[(tid, pos)] = pid
        pid += 1
today = date.today()
gid = 1
# Round robin, 8 rounds. Team 1 (AAA) is a sieve for FORWARDS (they take 6 shots vs it, 2 elsewhere)
# but tight on defensemen (0 vs it, 1 elsewhere).
pairs = [(a, b) for a in range(1, 6) for b in range(1, 6) if a < b]
for rnd in range(4):
    for a, b in pairs:
        d = today - timedelta(days=100 - rnd * 20 - pairs.index((a, b)))
        db.add(LeagueGame(id=gid, league="nhl", ext_id=str(gid), season=2026, game_date=d, home_team_id=a, away_team_id=b,
                          home_score=3, away_score=2, completed=True))
        for side, opp in ((a, b), (b, a)):
            fwd = 6 if opp == 1 else 2
            dmn = 0 if opp == 1 else 1
            db.add(LeaguePlayerGameStat(league="nhl", game_id=gid, player_id=players[(side, "C")], team_id=side,
                                        usage=18, stats={"sog": fwd}))
            db.add(LeaguePlayerGameStat(league="nhl", game_id=gid, player_id=players[(side, "D")], team_id=side,
                                        usage=20, stats={"sog": dmn}))
        gid += 1
db.add(LeagueGame(id=999, league="nhl", ext_id="999", season=2026, game_date=today + timedelta(days=1), home_team_id=2,
                  away_team_id=1, completed=False))
db.commit()

spec = props.market("nhl", "SHOTS_ON_GOAL")
f_fwd, note = props.position_factor(db, "nhl", "SHOTS_ON_GOAL", spec, 1, None, "F")
f_d, _ = props.position_factor(db, "nhl", "SHOTS_ON_GOAL", spec, 1, None, "D")
check("V1: a defence that gives forwards shots lifts forwards...", f_fwd > 1.05, True)
check("...and the same defence held defensemen down", f_d < 0.95, True)
check("capped at +-15%", (f_fwd <= 1.15, f_d >= 0.85), (True, True))
ctx = props.context_line(db, "nhl", "SHOTS_ON_GOAL", spec, 1, None, "F")
check("NFL-style context line, by position", (ctx["text"].startswith("Allows the 1st-most shots on goal to forwards"),
                                              ctx["rank"], ctx["of"], ctx["games"]), (True, 1, 5, 6))
ctx_team = props.context_line(db, "nhl", "SHOTS_ON_GOAL", spec, 1, None, None)
check("team-level line (what V0 uses): no position, last 10", ("to forwards" in ctx_team["text"], ctx_team["games"]),
      (False, 10))

fwd_id = players[(2, "C")]
v0 = props.project(db, "nhl", fwd_id, "SHOTS_ON_GOAL", 1)
v1 = props.project(db, "nhl", fwd_id, "SHOTS_ON_GOAL", 1, opp_mode="position")
check("live stays on V0 until the test passes", props.OPP_MODE.get("nhl"), None)
d_id = players[(2, "D")]
d0 = props.project(db, "nhl", d_id, "SHOTS_ON_GOAL", 1)
d1 = props.project(db, "nhl", d_id, "SHOTS_ON_GOAL", 1, opp_mode="position")
check("the point of V1: V0 lifts a defenseman vs a team that only leaks to forwards; V1 lowers him",
      (d0["mean"] > d0["form"], d1["mean"] < d1["form"]), (True, True))
check("the live projection carries the context line", (v0["defense_context"] or {}).get("group"), "team")
pr = props.price(db, "nhl", fwd_id, "SHOTS_ON_GOAL", 1)
check("price() passes it to the API", bool(pr["defense_context"]["text"]), True)
check("no context when asked not to (backtests)", props.project(db, "nhl", fwd_id, "SHOTS_ON_GOAL", 1,
                                                               context=False)["defense_context"], None)
db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
