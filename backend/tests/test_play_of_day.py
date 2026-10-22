"""Play of the Day (item 23f): chosen by rule, frozen once written, every result kept."""
import os
import sys
import types
from datetime import datetime, timedelta

DB = "/tmp/fieldday_potd.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402,F401
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from hub import home, play_of_day as potd  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
MORNING = datetime(2026, 10, 21, 11, 0, tzinfo=potd.ET)
TODAY = MORNING.date()


def pick(pid, prob, gap=1.0, book="prizepicks", gid=900, day=TODAY, direction="UNDER"):
    return {"league": "nba", "game_id": gid, "game_date": day.isoformat(), "matchup": "BOS @ DET",
            "player_id": pid, "player_name": f"Player {pid}", "team_abbr": "DET", "position": "C", "is_home": True,
            "opponent_team_id": 2, "prop": "PTS", "line": 14.5, "line_book": book, "direction": direction,
            "probability": prob, "gap_sds": gap, "projected": 11.2, "recent_avg": 10.4}


PICKS = [pick(1, 78), pick(2, 84, book=None),                 # best chance but no posted line
         pick(3, 85, gap=4.0),                                 # too big a gap: likely a data error
         pick(4, 83, day=TODAY + timedelta(days=3)),           # not today/tomorrow
         pick(5, 80)]                                          # the rule's choice
home.top_picks = lambda db: {"picks": PICKS}

check("before 10am ET nothing is written", potd.ensure_today(db, now=MORNING.replace(hour=8)), None)
row = potd.ensure_today(db, now=MORNING)
check("rule: posted line, sane gap, today/tomorrow, highest calibrated chance", row.player_id, "5")
check("plain reason sentence", row.reason, "Averaging 10.4 points lately; we expect about 11.2 against a line of 14.5 - we lean under.")
PICKS.insert(0, pick(6, 85))
check("frozen: a better pick later doesn't replace it", potd.ensure_today(db, now=MORNING + timedelta(hours=3)).player_id, "5")
saved = list(PICKS)
PICKS[:] = [pick(5, 90, day=TODAY + timedelta(days=1)), pick(7, 70, day=TODAY + timedelta(days=1))]
check("next day: the same player isn't repeated", potd.choose(db, now=MORNING + timedelta(days=1))["player_id"], 7)
PICKS[:] = saved

# --- settles from the box score, losses included ---------------------------------------------------
db.add_all([Team(id=1, full_name="Detroit", abbreviation="DET"), Team(id=2, full_name="Boston", abbreviation="BOS"),
            Player(id=5, full_name="Player 5"),
            Game(id=900, game_date=TODAY, home_team_id=1, away_team_id=2, home_team_score=101, away_team_score=99)])
db.add(PlayerGameStats(player_id=5, game_id=900, team_id=1, is_home=True, points=17, minutes_played=30))
db.commit()
check("settled after the game", potd.settle_pending(db), 1)
db.refresh(row)
check("a miss is recorded as a miss (under 14.5, he scored 17)", (row.actual, row.outcome), (17.0, "miss"))
check("record counts it", potd.record(db), {"hits": 0, "n": 1})
check("history keeps it", [h["outcome"] for h in potd.history(db)], ["miss"])

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
