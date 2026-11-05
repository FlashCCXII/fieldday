"""NBA phase C: per-minute rates of teammates when a rotation player is newly out (analysis/nba_rate_study.py)."""
import os
import random
import sys
from datetime import date, timedelta

DB = "/tmp/fieldday_rate.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from analysis import nba_rate_study as rs  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


check("bins: -4 and +4 and +8 open the next bin", [rs.bin_of(x) for x in (-4.01, -4.0, 3.99, 4.0, 7.99, 8.0)],
      [0, 1, 1, 2, 2, 3])

# --- frame: which team-games count, who's scored -------------------------------------------------
BASE = {"A": (34, 1.0), "B": (28, 0.5), "C": (20, 0.5), "D": (14, 0.5), "E": (8, 0.5)}
D0 = date(2025, 11, 1)


def game(i, out=(), extra=None):
    players = {}
    for pid, (mins, rate) in BASE.items():
        if pid in out:
            continue
        m, r = mins, rate
        if extra and pid in extra:
            m, r = mins + extra[pid][0], (rate * mins + extra[pid][1] * extra[pid][0]) / (mins + extra[pid][0])
        players[pid] = {"min": float(m), "pts": r * m, "reb": 0.2 * m, "ast": 0.1 * m, "fga": 0.4 * m}
    return {"game": i, "date": D0 + timedelta(days=2 * i), "season": 2025, "players": players}


games = [game(i) for i in range(12)]
games.append(game(12, out=("A",), extra={"B": (8, 0.25)}))            # A newly out: B +8 min at half rate
games += [game(13), game(14), game(15)]
games += [game(16, out=("A",)), game(17, out=("A",)), game(18, out=("A",))]   # 16, 17 new; 18 longer
games += [game(19)]
rows = rs.frame({1: games})
sets = {}
for r in rows:
    sets.setdefault(r["cluster"][1], r["set"])
check("a new absence (played 2 of the last 3, out now)", sets.get(12), "absence")
check("everyone back: control", sets.get(13), "control")
check("still 'new' while he played 2 of the last 3", sets.get(17), "absence")
check("longer absence only: left out", 18 in sets, False)
check("the first 5 team-games of a season: no baseline yet", any(g in sets for g in range(5)), False)
b12 = next(r for r in rows if r["cluster"] == (1, 12) and r["e"]["pts"] and abs(r["dm"] - 8) < 1e-9)
check("expected = his baseline rate x his minutes tonight", (round(b12["e"]["pts"], 3), round(b12["y"]["pts"], 3), b12["bin"]),
      (round(0.5 * 36, 3), round(0.5 * 28 + 0.25 * 8, 3), 3))
check("players under 10 baseline minutes aren't scored", any(abs(r["dm"]) < 1e-9 and r["e"]["reb"] == 0.2 * 8
                                                             for r in rows), False)

# --- estimates ---------------------------------------------------------------------------------


def synth(n_abs, n_ctl, abs_rate, ctl_rate, noise=0.05, seed=1):
    rng = random.Random(seed)
    out = []
    for which, n, rate in (("absence", n_abs, abs_rate), ("control", n_ctl, ctl_rate)):
        for c in range(n):
            for dm, r in ((6.0, rate), (0.0, 1.0), (-6.0, 1.0)):
                e = 10.0
                y = e * r * (1 + rng.uniform(-noise, noise))
                out.append({"cluster": (which, c), "set": which, "bin": rs.bin_of(dm), "dm": dm,
                            "y": {s: y for s in rs.STATS}, "e": {s: e for s in rs.STATS}})
    return out


res = rs.evaluate(synth(400, 800, 0.85, 1.0), boot=300)
pts = res["stats"]["pts"]
check("absorbers at 85% of their rate: R < 0, CI below 0", (round(pts["R_absorb"]["est"], 2), pts["R_absorb"]["hi"] < 0),
      (round(__import__("math").log(0.85), 2), True))
check("absence-specific: D below 0", pts["D_absorb"]["hi"] < 0, True)
check("reading: absence-specific -> absence rate term", rs.decide(res).startswith("rate falls, absence-specific"), True)

both = rs.evaluate(synth(400, 800, 0.85, 0.85), boot=300)
check("extra minutes cost rate everywhere: D includes 0 -> general curve",
      rs.decide(both).startswith("rate falls with extra minutes in general"), True)
flat = rs.evaluate(synth(400, 800, 1.0, 1.0), boot=300)
check("no change, powered: the rate isn't the cause", rs.decide(flat).startswith("rate isn't the cause"), True)
tiny = rs.evaluate(synth(4, 8, 0.85, 1.0, noise=0.9), boot=300)
check("tiny and noisy: underpowered, not 'no effect'", rs.decide(tiny).startswith("underpowered"), True)
text = rs.report(res)
check("report: estimates, bins and the fixed reading", all(k in text for k in ("R absorbers", "+4 to +8", "Reading")), True)
check("no control games: no result, no crash", rs.decide(rs.evaluate([r for r in synth(5, 0, 1, 1)], boot=50)),
      "no result (not enough data)")

# --- load: regular season only, players with minutes ------------------------------------------
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from basketball.models import Game, PlayerGameStats, Player, Team  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([Team(id=1, full_name="A", abbreviation="AAA"), Team(id=2, full_name="B", abbreviation="BBB")])
db.add_all([Player(id=10, full_name="P10"), Player(id=11, full_name="P11")])
db.add_all([Game(id=1, game_date=date(2025, 10, 10), home_team_id=1, away_team_id=2, home_team_score=100,
                 away_team_score=90, season_type=1),
            Game(id=2, game_date=date(2025, 10, 25), home_team_id=1, away_team_id=2, home_team_score=100,
                 away_team_score=90, season_type=2),
            Game(id=3, game_date=date(2025, 10, 27), home_team_id=1, away_team_id=2, season_type=2)])
db.add_all([PlayerGameStats(player_id=10, game_id=g, team_id=1, minutes_played=30, points=20) for g in (1, 2, 3)])
db.add(PlayerGameStats(player_id=11, game_id=2, team_id=1, minutes_played=0, points=0))
db.commit()
tg = rs.load(db)
check("load: preseason and unplayed games out, 0-minute rows out", [(g["game"], sorted(g["players"])) for g in tg[1]],
      [(2, [10])])
check("load: NBA season from the date", tg[1][0]["season"], 2025)
db.close()

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
