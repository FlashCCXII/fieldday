"""Playbook (item 24): highest-likelihood legs under the user's filters, honestly combined."""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_playbook.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from playbook.generator import Filters, generate  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


TODAY = date(2026, 10, 21)


def p(pid, game, prob, gap=0.5, league="nba", team="DET", prop="PTS", side="UNDER", day=0, book="prizepicks"):
    return {"league": league, "game_id": game, "game_date": (TODAY + timedelta(days=day)).isoformat(),
            "matchup": "X @ Y", "player_id": pid, "player_name": f"P{pid}", "team_abbr": team, "position": "G",
            "is_home": True, "opponent_team_id": 1, "prop": prop, "line": 10.5, "line_book": book,
            "direction": side, "probability": prob, "gap_sds": gap, "projected": 9.0, "recent_avg": 9.5}


POOL = [p(1, 100, 72), p(2, 100, 70, team="BOS"), p(3, 200, 68), p(4, 300, 64, gap=1.8, prop="REB"),
        p(5, 400, 58, gap=2.2, side="OVER"), p(6, 500, 54), p(7, 600, 66, league="nhl", prop="SHOTS_ON_GOAL", day=3),
        p(8, 700, 61, book=None)]
ids = lambda out: [l["player_id"] for l in out["legs"]]  # noqa: E731
F = lambda **kw: Filters(**{"min_chance": 50, **kw})  # noqa: E731  (fixtures sit in the 50s-70s)

# --- the floor, the rules, the seed ---------------------------------------------------------------
runs = [generate(POOL, F(legs=3, min_chance=60, seed=s), TODAY) for s in range(1, 60)]
check("floor holds on every sample (variety never drops below the chance setting)",
      all(l["probability"] >= 60 for r in runs for l in r["legs"]), True)
check("one pick per game on every sample", all(len({l["game_id"] for l in r["legs"]}) == len(r["legs"]) for r in runs), True)
check("sampling, not always the top: more than one distinct slip", len({tuple(sorted(ids(r))) for r in runs}) > 1, True)
check("same seed, same slip", ids(generate(POOL, F(legs=3, seed=7), TODAY)), ids(generate(POOL, F(legs=3, seed=7), TODAY)))
check("every result carries its seed", isinstance(generate(POOL, F(legs=3), TODAY)["seed"], int), True)
check("default floor is 70%", generate(POOL, Filters(legs=2, seed=1), TODAY)["min_chance"], 70)

out = generate(POOL, F(legs=2, min_chance=70, max_per_game=2, seed=3), TODAY)
check("what we show: average chance, expected hits, all-hit only as a detail",
      (out["avg_chance"], out["expected_hits"], out["all_hit"], out["same_game"]),
      (71, 1.4, round(72 * 70 / 100, 1), True))
check("no estimate/independent/style wording anywhere in the result",
      any(w in str(out).lower() for w in ("estimate", "independent", "highest-likelihood", "balanced")), False)

check("summary: one sport", generate(POOL, F(legs=2, sports=["nba"], seed=1), TODAY)["summary"], "2 picks from 2 different NBA games.")
mixed = [p(51, 1, 75), p(52, 2, 74, league="nhl", prop="SHOTS_ON_GOAL")]
check("summary: two sports", generate(mixed, F(legs=2, seed=1), TODAY)["summary"], "2 picks from 2 different games (NBA, NHL).")

# --- filters (pools sized so the result is fully determined) -----------------------------------------
check("sports filter", set(l["league"] for l in generate(POOL, F(legs=3, sports=["nhl"]), TODAY)["legs"]), {"nhl"})
check("today only drops the later NHL game",
      any(7 in ids(generate(POOL, F(legs=4, window="today", seed=s), TODAY)) for s in range(20)), False)
check("posted lines only", any(8 in ids(generate(POOL, F(legs=6, posted_only=True, seed=s), TODAY)) for s in range(20)), False)
check("never-include a player", any(1 in ids(generate(POOL, F(legs=3, never_players=["nba:1"], seed=s), TODAY)) for s in range(20)), False)
check("must-include a player", all(6 in ids(generate(POOL, F(legs=3, must_players=["nba:6"], seed=s), TODAY)) for s in range(10)), True)
first = generate(POOL, F(legs=3, seed=5), TODAY)
lk, dk = first["legs"][1]["key"], first["legs"][0]["key"]
swap = generate(POOL, F(legs=3, locked=[lk], exclude_keys=[dk], seed=9), TODAY)
check("lock one, swap another: locked stays, swapped leg gone",
      (lk in [l["key"] for l in swap["legs"]], dk in [l["key"] for l in swap["legs"]]), (True, False))
few = generate(POOL, F(legs=8, min_chance=60), TODAY)
check("too few: says so and what to loosen - never fills with weak picks",
      (few["too_few"]["have"] < 8, bool(few["too_few"]["loosen"]), all(l["probability"] >= 60 for l in few["legs"])),
      (True, True, True))
check("small pool: plain message instead of silent repeats",
      any(n.startswith("Only 6 picks match.") for n in generate(POOL, F(legs=3, min_chance=60), TODAY)["notes"]), True)

# Markets are per sport: NHL assists aren't NBA assists, and narrowing one
# sport's markets leaves the other sports alone.
MK = [p(11, 10, 70, prop="AST"), p(12, 11, 69, league="nhl", prop="ASSISTS"), p(13, 12, 68, prop="PTS"),
      p(14, 13, 67, league="nhl", prop="SHOTS_ON_GOAL")]
check("nba:AST narrows NBA only; NHL untouched",
      sorted(ids(generate(MK, F(legs=4, include_markets=["nba:AST"]), TODAY))), [11, 12, 14])
check("exclude is per sport too",
      sorted(ids(generate(MK, F(legs=4, exclude_markets=["nhl:ASSISTS"]), TODAY))), [11, 13, 14])
check("a bare market name still works (older clients)",
      ids(generate(MK, F(legs=4, include_markets=["PTS"]), TODAY)), [13])

# Minimum games (default 5): rookies with a game or two of data are skipped
# unless the user names them; unknown counts (None) are never held back.
GP = [{**p(21, 30, 80), "games_played": 2}, {**p(22, 31, 70), "games_played": 300},
      {**p(23, 32, 69), "games_played": None}, {**p(24, 33, 68), "games_played": 5}]
gp = generate(GP, F(legs=4), TODAY)
check("rookie (2 games) skipped by default; 5+ and unknown kept", sorted(ids(gp)), [22, 23, 24])
check("says how many were held back", gp["skipped_new"], 1)
check("min_games=0 lets everyone in", 21 in ids(generate(GP, F(legs=4, min_games=0), TODAY)), True)
check("a must-include rookie is exempt", 21 in ids(generate(GP, F(legs=2, must_players=["nba:21"]), TODAY)), True)

# Teams: "only" narrows its own sport; exclude removes.
TM = [p(31, 40, 70, team="DAL"), p(32, 41, 69, team="BOS"), p(33, 42, 68, league="nhl", team="DAL", prop="SHOTS_ON_GOAL")]
check("only DAL (NBA): NBA legs are Mavericks, NHL untouched",
      sorted(ids(generate(TM, F(legs=3, include_teams=["nba:DAL"]), TODAY))), [31, 33])
check("exclude BOS (NBA)", 32 in ids(generate(TM, F(legs=3, exclude_teams=["nba:BOS"]), TODAY)), False)
check("exclude is per sport (NHL DAL stays when NBA DAL is out)",
      sorted(ids(generate(TM, F(legs=3, exclude_teams=["nba:DAL"]), TODAY))), [32, 33])

# --- 24g acceptance: regenerate gives different slips ---------------------------------------------
BIG = [p(100 + i, 1000 + i, 70 + (i % 15), team=f"T{i}") for i in range(30)]   # 30 picks, 30 games, 70-84%
recent, slips, probs = [], [], []
for n in range(10):
    r = generate(BIG, Filters(legs=6, min_chance=70, recent_keys=[k for s in recent[-3:] for k in s]), TODAY)
    keys = [l["key"] for l in r["legs"]]
    slips.append(set(keys))
    probs += [l["probability"] for l in r["legs"]]
    recent.append(keys)
overlaps = [len(a & b) / 6 for a, b in zip(slips, slips[1:])]
check("10 regenerations: at least 8 different slips", len({frozenset(s) for s in slips}) >= 8, True)
check("average overlap between consecutive slips is half or less", sum(overlaps) / len(overlaps) <= 0.5, True)
check("each regenerate keeps at most half of the previous slip", max(overlaps) <= 0.5, True)
check("and every pick still clears 70%", min(probs) >= 70, True)
locked_key = recent[-1][0]
r = generate(BIG, Filters(legs=6, min_chance=70, locked=[locked_key], recent_keys=recent[-1]), TODAY)
check("locked picks don't count against the repeat cap", locked_key in [l["key"] for l in r["legs"]], True)

# --- endpoint: free daily limit, refinements free, Field Pass unlimited ------------------------------
import main  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from fastapi import Depends  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from hub import home  # noqa: E402
import core.clock as clock  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
db.add(User(id=1, email="u@x"))
db.commit()
home.top_picks = lambda db: {"picks": POOL}
clock.sports_today = lambda: TODAY
main.app.dependency_overrides[main.get_current_user] = lambda s=Depends(main.get_db): s.get(User, 1)
c = TestClient(main.app)
codes = [c.post("/slips/generate", json={"legs": 2}).status_code for _ in range(4)]
check("free: 3 a day, then a clear 429", codes, [200, 200, 200, 429])
check("swaps/locks still work after the limit",
      c.post("/slips/generate", json={"legs": 2, "exclude_keys": ["nba:100:1:PTS"]}).status_code, 200)
check("bad input refused", c.post("/slips/generate", json={"legs": 12}).status_code, 422)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
