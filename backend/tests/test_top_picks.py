"""
Top Picks.

The screen ranks the model's strongest DISAGREEMENTS with recent form, not
"highest confidence". Two reasons, both of which these tests pin:

  1. A line at the projection is a coin flip by construction. Rank by
     probability at the model's own number and every pick sits near 50% and
     the order carries no information. The line has to come from somewhere
     else - here, the player's recent average, because props track recent form.

  2. Ranking by raw confidence would fill the list with exactly the picks the
     backtest says are least trustworthy: stated 85% hit 75.8%, stated 95% hit
     83.8%, and those buckets are populated only by low-variance players whose
     sd is understated. Anything above 80% is withheld.

Runs against SQLite with a small hand-built slate.
"""
import os
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam
import main as api

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- A two-game slate, next weekend ----------------------------------------
TODAY = date.today()
KICKOFF = TODAY + timedelta(days=3)

db.add_all([
    NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
    NFLTeam(id=2, team_abbr="DEN", team_name="Broncos"),
    NFLPlayer(id="wr1", display_name="Steady Receiver", position="WR", team_abbr="KC"),
    NFLPlayer(id="wr2", display_name="Trending Receiver", position="WR", team_abbr="KC"),
    NFLPlayer(id="qb1", display_name="Starting QB", position="QB", team_abbr="DEN"),
    # A second genuine disagreement on the other side of the ball. Before the
    # one-pick-per-player rule the list reached two entries by listing the
    # trending receiver twice (yards AND receptions) - the duplication testers
    # complained about - so the fixture needs two distinct players to test the
    # limit honestly.
    NFLPlayer(id="wr3", display_name="Second Trender", position="WR", team_abbr="DEN"),
])

# Ten played games of history, then the upcoming fixture with no score.
for i in range(10):
    gid = 500 + i
    db.add(NFLGame(id=gid, game_id_str=f"h{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(10 - i) * 7),
                   home_team_abbr="KC", away_team_abbr="DEN",
                   home_score=24, away_score=20))
    # Flat and predictable - the model should agree with recent form.
    db.add(NFLPlayerGameStats(player_id="wr1", game_id=gid, team_abbr="KC",
                              receptions=5, receiving_yards=60.0, targets=7,
                              offense_snaps=55))
    # Climbing hard, so a decayed projection lands well above the flat mean.
    db.add(NFLPlayerGameStats(player_id="wr2", game_id=gid, team_abbr="KC",
                              receptions=2 + i, receiving_yards=15.0 + i * 12,
                              targets=3 + i, offense_snaps=30 + i * 3))
    db.add(NFLPlayerGameStats(player_id="wr3", game_id=gid, team_abbr="DEN",
                              receptions=3 + i, receiving_yards=25.0 + i * 10,
                              targets=4 + i, offense_snaps=40 + i * 2))
    db.add(NFLPlayerGameStats(player_id="qb1", game_id=gid, team_abbr="DEN",
                              pass_attempts=32, pass_completions=21,
                              passing_yards=250.0, passing_tds=2,
                              offense_snaps=65))

db.add(NFLGame(id=900, game_id_str="upcoming", season=2026, week=11,
               game_date=KICKOFF, home_team_abbr="KC", away_team_abbr="DEN"))
db.commit()


def get_picks(**kw):
    return api.get_top_picks(league="nfl", db=db, **kw)


# === 1. It returns something, and only for unplayed games ===================
print("--- the slate ---")
picks = get_picks(days=10, limit=50)
check("picks are produced", len(picks) > 0, True)
check("only the upcoming fixture", {p.game_id for p in picks}, {900})
check("no finished games", all(p.game_date >= TODAY for p in picks), True)
for p in picks[:6]:
    print(f"    {p.player_name:<20} {p.prop:<16} {p.direction:<6}{p.line:>7.1f}"
          f"   proj {p.projected:>6.1f}   gap {p.gap_sds:+.2f}sd   {p.probability}%")


# === 2. The line is NOT the projection ======================================
print("--- the line comes from recent form, not the projection ---")
# This is the whole design. If line == projection then P(over) is ~50% for
# every pick and the ranking is meaningless.
for p in picks:
    check(f"line is the .5 line nearest the recent average ({p.player_name} {p.prop})",
          p.line, __import__("core.top_picks").top_picks.stand_in_line(p.recent_avg))
check("at least one line differs from its projection",
      any(abs(p.line - p.projected) > 0.4 for p in picks), True)


# === 3. Ranked by disagreement, descending ==================================
print("--- ranking ---")
gaps = [abs(p.gap_sds) for p in picks]
check("sorted by |gap| descending", gaps, sorted(gaps, reverse=True))
# The climbing receiver should outrank the flat one: the model disagrees with
# his season average, which is exactly what this list is for.
by_player = {}
for p in picks:
    by_player.setdefault(p.player_name, []).append(abs(p.gap_sds))
if "Trending Receiver" in by_player and "Steady Receiver" in by_player:
    check("a trending player outranks a flat one",
          max(by_player["Trending Receiver"]) > max(by_player["Steady Receiver"]),
          True)


# === 4. The confidence cap ==================================================
print("--- the 80% cap ---")
# Stated 85% hit 75.8% and stated 95% hit 83.8% in the walk-forward backtest,
# and those buckets are populated only by low-variance players. Withheld.
check("nothing above the cap", all(p.probability <= api.TOP_PICK_MAX_PROBABILITY
                                   for p in picks), True)
check("every probability is a real percentage",
      all(0 <= p.probability <= 100 for p in picks), True)

# === 5. Near-agreement is filtered out ======================================
print("--- picks that say nothing are dropped ---")
# A projection sitting on recent form tells the user nothing a glance at the
# box score wouldn't.
check("no pick below the gap threshold",
      all(abs(p.gap_sds) >= api.TOP_PICK_MIN_GAP_SDS for p in picks), True)


# === 6. Direction agrees with the numbers ===================================
print("--- direction ---")
for p in picks:
    want = "OVER" if p.projected > p.line else "UNDER"
    check(f"direction matches ({p.player_name} {p.prop})", p.direction, want)


# === 7. Shape the client needs ==============================================
print("--- payload ---")
first = picks[0]
check("carries the game for deep-linking", first.game_id, 900)
check("carries the opponent for bet tracking", first.opponent_team_id is not None, True)
check("carries the player id", bool(first.player_id), True)
check("labels the matchup", "@" in first.matchup, True)
check("limit is honoured", len(get_picks(days=10, limit=2)), 2)

# Markets are scoped by position - a receiver must never be offered a QB prop.
wr_props = {p.prop for p in picks if p.position == "WR"}
check("receivers get no passing markets",
      wr_props & {"PASSING_YARDS", "PASSING_TDS"}, set())


# === 8. Only the current game week ==========================================
print("--- one week at a time ---")
# An eight-day window crosses a Tuesday and picks up TWO NFL weeks. Ranking
# them together mixes this Sunday with next, and the older week's picks sit at
# the top going stale.
db.add(NFLGame(id=901, game_id_str="wk12", season=2026, week=12,
               game_date=KICKOFF + timedelta(days=7),
               home_team_abbr="DEN", away_team_abbr="KC"))
db.commit()

wide = api.get_top_picks(league="nfl", db=db, days=30, limit=50)
check("a later week is excluded even when inside the window",
      {p.game_id for p in wide}, {900})
one = api.get_top_picks(league="nfl", db=db, days=30, limit=50, game_id=900)
check("game filter: only that game's picks", {p.game_id for p in one}, {900})
check("game filter: includes every pick the slate gives for that game",
      {(p.player_id, p.prop) for p in wide if p.game_id == 900} <= {(p.player_id, p.prop) for p in one}, True)
from collections import Counter as _C  # noqa: E402
check("game filter: at most two markets per player, at most 10 picks",
      (max(_C(p.player_id for p in one).values()) <= 2, len(one) <= 10), (True, True))
check("game filter reaches a game outside this week's slate",
      all(p.game_id == 901 for p in api.get_top_picks(league="nfl", db=db, days=30, limit=50, game_id=901)), True)

# And once this week is played, the list should move on rather than empty out.
db.query(NFLGame).filter(NFLGame.id == 900).update(
    {"home_score": 21, "away_score": 17})
db.commit()
after = api.get_top_picks(league="nfl", db=db, days=30, limit=50)
check("after this week finishes, the next one is used",
      {p.game_id for p in after} <= {901}, True)

from main import _current_slate
from core.models import Sport as _Sport


class _M:
    def __init__(self, gid, week, day, score=None, start_at=None):
        self.game_id, self.week, self.game_date, self.home_score = gid, week, day, score
        self.start_at = start_at


# The earliest UNPLAYED week, not the smallest number present - a window opened
# on a Monday still holds the tail of the current week.
mixed = [_M(1, 11, TODAY - timedelta(days=1), 24), _M(2, 11, TODAY), _M(3, 12, TODAY + timedelta(days=7))]
check("played games never define the week",
      {m.game_id for m in _current_slate(mixed, _Sport.FOOTBALL)}, {2})

# NBA has no weeks; a slate means tonight.
nba = [_M(10, None, TODAY), _M(11, None, TODAY), _M(12, None, TODAY + timedelta(days=1))]
check("NBA scopes to the next date instead",
      {m.game_id for m in _current_slate(nba, _Sport.BASKETBALL)}, {10, 11})
check("an empty slate is handled", _current_slate([], _Sport.FOOTBALL), [])

# Reported Oct 2026: once tonight's games tipped off (no scores yet), NBA
# vanished from Top Picks/Playbook until morning. Started = played for slating.
_past = "2000-01-01T00:00:00Z"
tipped = [_M(20, None, TODAY, start_at=_past), _M(21, None, TODAY, start_at=_past),
          _M(22, None, TODAY + timedelta(days=1), start_at="2999-01-01T00:00:00Z")]
check("started-but-unscored games don't pin the slate",
      {m.game_id for m in _current_slate(tipped, _Sport.BASKETBALL)}, {22})


from core.top_picks import calibrated as _cal  # noqa: E402
check("calibration: unchanged up to 70, then halved", [round(_cal(x)) for x in (55, 70, 80, 93, 100)], [55, 70, 75, 82, 85])
check("calibration keeps the order (strongest still strongest)", _cal(93) > _cal(88) > _cal(75), True)
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
