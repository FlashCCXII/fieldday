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

out = generate(POOL, Filters(legs=3, style="safer"), TODAY)
check("safer: top chances, one per game", ids(out), [1, 3, 7])
check("combined is the product, labelled an estimate", (out["combined"], "Estimate" in out["combined_note"]),
      (round(72 * 68 * 66 / 10000, 1), True))
check("each leg has a plain reason", all(l["reason"].startswith("Averaging") for l in out["legs"]), True)
big = ids(generate(POOL, Filters(legs=3, style="bigger"), TODAY))
check("bigger swing brings in the long-gap legs safer leaves out", (4 in big, 5 in big), (True, True))
check("sports filter", set(l["league"] for l in generate(POOL, Filters(legs=3, sports=["nhl"]), TODAY)["legs"]), {"nhl"})
check("today only drops the later NHL game", 7 in ids(generate(POOL, Filters(legs=4, window="today", style="safer"), TODAY)), False)
check("same-game allowed: both game-100 legs, combined flagged",
      (ids(generate(POOL, Filters(legs=2, style="safer", max_per_game=2), TODAY)),
       "same game" in generate(POOL, Filters(legs=2, style="safer", max_per_game=2), TODAY)["combined_note"]),
      ([1, 2], True))
check("posted lines only", 8 in ids(generate(POOL, Filters(legs=6, style="bigger", posted_only=True), TODAY)), False)
check("never-include a player", 1 in ids(generate(POOL, Filters(legs=3, style="safer", never_players=["nba:1"]), TODAY)), False)
check("must-include a player", 6 in ids(generate(POOL, Filters(legs=3, style="bigger", must_players=["nba:6"]), TODAY)), True)
locked = generate(POOL, Filters(legs=3, style="safer"), TODAY)["legs"][1]["key"]
swap = generate(POOL, Filters(legs=3, style="safer", locked=[locked],
                              exclude_keys=[generate(POOL, Filters(legs=3, style="safer"), TODAY)["legs"][0]["key"]]), TODAY)
check("lock one, swap another: locked stays, swapped leg replaced", (3 in ids(swap), 1 in ids(swap)), (True, False))
few = generate(POOL, Filters(legs=8, style="safer"), TODAY)
check("too few: says so and what to loosen - never fills with weak picks",
      (few["too_few"]["have"] < 8, bool(few["too_few"]["loosen"]), all(l["probability"] >= 60 for l in few["legs"])),
      (True, True, True))
check("deterministic for the same input", ids(generate(POOL, Filters(legs=3), TODAY)), ids(generate(POOL, Filters(legs=3), TODAY)))

# Markets are per sport: NHL assists aren't NBA assists, and narrowing one
# sport's markets leaves the other sports alone.
MK = [p(11, 10, 70, prop="AST"), p(12, 11, 69, league="nhl", prop="ASSISTS"), p(13, 12, 68, prop="PTS"),
      p(14, 13, 67, league="nhl", prop="SHOTS_ON_GOAL")]
check("nba:AST narrows NBA only; NHL untouched",
      sorted(ids(generate(MK, Filters(legs=4, style="safer", include_markets=["nba:AST"]), TODAY))), [11, 12, 14])
check("exclude is per sport too",
      sorted(ids(generate(MK, Filters(legs=4, style="safer", exclude_markets=["nhl:ASSISTS"]), TODAY))), [11, 13, 14])

# Minimum games (default 5): rookies with a game or two of data are skipped
# unless the user names them; unknown counts (None) are never held back.
GP = [{**p(21, 30, 80), "games_played": 2}, {**p(22, 31, 70), "games_played": 300},
      {**p(23, 32, 69), "games_played": None}, {**p(24, 33, 68), "games_played": 5}]
gp = generate(GP, Filters(legs=4, style="safer"), TODAY)
check("rookie (2 games) skipped by default; 5+ and unknown kept", sorted(ids(gp)), [22, 23, 24])
check("says how many were held back", gp["skipped_new"], 1)
check("min_games=0 lets everyone in", 21 in ids(generate(GP, Filters(legs=4, style="safer", min_games=0), TODAY)), True)
check("a must-include rookie is exempt",
      21 in ids(generate(GP, Filters(legs=2, style="safer", must_players=["nba:21"]), TODAY)), True)

# Teams: "only" narrows its own sport; exclude removes.
TM = [p(31, 40, 70, team="DAL"), p(32, 41, 69, team="BOS"), p(33, 42, 68, league="nhl", team="DAL", prop="SHOTS_ON_GOAL")]
check("only DAL (NBA): NBA legs are Mavericks, NHL untouched",
      sorted(ids(generate(TM, Filters(legs=3, style="safer", include_teams=["nba:DAL"]), TODAY))), [31, 33])
check("exclude BOS (NBA)", 32 in ids(generate(TM, Filters(legs=3, style="safer", exclude_teams=["nba:BOS"]), TODAY)), False)
check("exclude is per sport (NHL DAL stays when NBA DAL is out)",
      sorted(ids(generate(TM, Filters(legs=3, style="safer", exclude_teams=["nba:DAL"]), TODAY))), [32, 33])

check("a bare market name still works (older clients)",
      ids(generate(MK, Filters(legs=4, style="safer", include_markets=["PTS"]), TODAY)), [13])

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
