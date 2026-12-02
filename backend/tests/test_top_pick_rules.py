"""
Top Picks relevance and selection rules (core/top_picks.py), plus the endpoint
applying them.

Each case below is a problem seen on the live list:

  * the same receiver listed for yards AND receptions - one opinion, twice;
  * a depth receiver on a 6.5-yard line - a prop no book posts;
  * an OVER the model itself rated 49% (Rodgers, passing TDs over 0.5) -
    direction came from `projected > line`, the probability from a skewed or
    discrete distribution, and the two disagreed.
"""
import os
import random
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from core import top_picks as tp  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- 1. Would a book list this player? ---------------------------------------
print("1. role")
check("QB1 qualifies", tp.is_bookable_role("nfl", "QB", 1, 64), True)
check("QB2 does not - books price the starter", tp.is_bookable_role("nfl", "QB", 2, 5), False)
check("RB2 in a committee qualifies", tp.is_bookable_role("nfl", "RB", 2, 24), True)
check("RB3 does not", tp.is_bookable_role("nfl", "RB", 3, 22), False)
check("WR3 on real snaps qualifies", tp.is_bookable_role("nfl", "WR", 3, 41), True)
check("WR4 does not (the live #2 pick was a depth receiver)",
      tp.is_bookable_role("nfl", "WR", 4, 35), False)
check("a nominal WR3 on 15 snaps does not", tp.is_bookable_role("nfl", "WR", 3, 15), False)
check("TE2 does not", tp.is_bookable_role("nfl", "TE", 2, 40), False)
check("kickers are out of scope", tp.is_bookable_role("nfl", "K", 1, None), False)
check("unknown depth is not bookable", tp.is_bookable_role("nfl", "WR", None, 60), False)
check("NBA 7th man on real minutes qualifies", tp.is_bookable_role("nba", None, 7, 22), True)
check("NBA 8th man does not", tp.is_bookable_role("nba", None, 8, 22), False)
check("NBA starter on garbage minutes does not", tp.is_bookable_role("nba", None, 3, 9), False)

print("2. line floors")
check("6.5 receiving yards is not a real prop", tp.is_bookable_line("RECEIVING_YARDS", 6.5), False)
check("19.5 receiving yards is", tp.is_bookable_line("RECEIVING_YARDS", 19.5), True)
check("no posted line: the .5 line nearest recent form, as DFS apps post them",
      [tp.stand_in_line(x) for x in (0.8, 1.2, 2.3, 2.8, 61.2, 248.3)], [0.5, 1.5, 2.5, 2.5, 61.5, 248.5])
check("never a whole number, so never a push", all(tp.stand_in_line(x / 10) % 1 == 0.5 for x in range(0, 3000)), True)
check("never below 0.5", tp.stand_in_line(0.0), 0.5)


class _P:
    def __init__(self, book):
        self.line_book = book


cands = [tp.Candidate(player_id=i, game_id=i, score=s, probability=60, pick=_P(b))
         for i, (s, b) in enumerate([(2.0, None), (0.4, "prizepicks"), (1.5, None), (0.9, "underdog")])]
check("posted-line picks rank first, strongest first within each",
      [c.line_book for c in tp.select(cands, 4)], ["underdog", "prizepicks", None, None])
from hub import home  # noqa: E402
board = [{"line_book": None, "probability": 80}, {"line_book": "pick6", "probability": 61},
         {"line_book": "prizepicks", "probability": 70}]
check("the all-sports board too", [p["line_book"] for p in sorted(board, key=home.board_order)],
      ["prizepicks", "pick6", None])
check("1.0 receptions is not", tp.is_bookable_line("RECEPTIONS", 1.0), False)
check("passing TDs 0.5 is", tp.is_bookable_line("PASSING_TDS", 0.5), True)
check("a market with no floor passes", tp.is_bookable_line("SOMETHING_NEW", 0.5), True)

# --- 2. The side comes from the probability ---------------------------------
print("3. favoured side")
check("P(over)=0.49 recommends UNDER at 51, never OVER at 49",
      tp.favoured_side(0.49), ("UNDER", 51.0))
check("P(over)=0.61 recommends OVER at 61",
      (tp.favoured_side(0.61)[0], round(tp.favoured_side(0.61)[1])), ("OVER", 61))
random.seed(1)
check("never recommends a side below 50%, for any probability",
      all(tp.favoured_side(random.random())[1] >= 50 for _ in range(10_000)), True)

# --- 3. Selection -----------------------------------------------------------
print("4. selection")
C = tp.Candidate
cands = [
    C("wr1", "g1", 0.9, 70), C("wr1", "g1", 0.8, 68),   # same player, twice
    C("rb1", "g1", 0.7, 65), C("te1", "g1", 0.6, 60), C("qb1", "g1", 0.5, 58),
    C("wr9", "g1", 0.45, 57),                            # 5th from game 1
    C("wr2", "g2", 0.4, 56),
]
got = tp.select(cands, limit=10)
ids = [c.player_id for c in got]
check("one pick per player: the STRONGEST one is kept",
      [c.score for c in got if c.player_id == "wr1"], [0.9])
check("per-game cap of 4", sum(1 for c in got if c.game_id == "g1"), tp.PER_GAME_CAP)
check("the weakest game-1 pick is the one dropped", "wr9" in ids, False)
check("other games are unaffected", "wr2" in ids, True)
check("strongest first", [c.score for c in got], sorted([c.score for c in got], reverse=True))
check("limit honoured", len(tp.select(cands, limit=2)), 2)
check("empty in, empty out", tp.select([], limit=5), [])

# --- 4. Through the endpoint --------------------------------------------------
print("5. endpoint")
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from database.base import Base  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
import main as api  # noqa: E402

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
TODAY = date.today()
db.add_all([NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
            NFLTeam(id=2, team_abbr="DEN", team_name="Broncos")])

# Five KC receivers, all trending up hard, so each one WOULD be a pick on
# merit. Only the role and line rules should thin them out.
receivers = [  # (id, snaps, yards_base, yards_step, rec_base)
    ("wr_a", 60, 40, 10, 3),     # WR1
    ("wr_b", 52, 30, 9, 3),      # WR2
    ("wr_c", 44, 22, 7, 2),      # WR3
    ("wr_d", 36, 15, 6, 2),      # WR4 - never bookable
    ("wr_e", 12, 2, 1, 0),       # WR5 on 12 snaps, 6-yard lines
]
for pid, *_ in receivers:
    db.add(NFLPlayer(id=pid, display_name=pid, position="WR", team_abbr="KC"))
for i in range(10):
    gid = 500 + i
    db.add(NFLGame(id=gid, game_id_str=f"h{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(10 - i) * 7),
                   home_team_abbr="KC", away_team_abbr="DEN", home_score=24, away_score=20))
    for pid, snaps, yb, ys, rb in receivers:
        db.add(NFLPlayerGameStats(player_id=pid, game_id=gid, team_abbr="KC",
                                  offense_snaps=snaps, receptions=rb + i // 2,
                                  receiving_yards=float(yb + ys * i), targets=rb + i))
db.add(NFLGame(id=900, game_id_str="up", season=2026, week=11,
               game_date=TODAY + timedelta(days=3), home_team_abbr="KC", away_team_abbr="DEN"))
db.commit()

picks = api.get_top_picks(league="nfl", days=10, limit=50, db=db)
names = [p.player_name for p in picks]
print("   picks:", [(p.player_name, p.prop, p.direction, p.line, p.probability) for p in picks])
check("each player appears at most once", len(names), len(set(names)))
check("WR4 never appears", "wr_d" in names, False)
check("WR5 on 12 snaps never appears", "wr_e" in names, False)
check("every line clears its market floor",
      all(tp.is_bookable_line(p.prop, p.line) for p in picks), True)
check("every pick is >= 52% on its own side",
      all(p.probability >= tp.MIN_PROBABILITY for p in picks), True)
check("direction always agrees with projection vs line",
      all((p.direction == "OVER") == (p.projected > p.line) for p in picks), True)
check("depth rank is on the payload (so the UI can say WR2)",
      all(p.depth_rank in (1, 2, 3) for p in picks), True)
check("at most PER_GAME_CAP from the one game", len(picks) <= tp.PER_GAME_CAP, True)
check("the list is not empty - the rules thin it, they don't kill it", len(picks) > 0, True)

# 0.5 lines are over-only on DFS apps (NHL points/goals, like anytime TD).
check("no UNDER 0.5 - nobody offers it", tp.offered_side(0.5, "UNDER"), False)
check("OVER 0.5 is fine", tp.offered_side(0.5, "OVER"), True)
check("UNDER 1.5 is fine", tp.offered_side(1.5, "UNDER"), True)

print(f"\n{'=' * 60}")
for name, got_, want in FAIL:
    print(f"FAIL  {name}\n        got {got_!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
