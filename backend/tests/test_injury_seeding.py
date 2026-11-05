"""
Seeding the injury report.

Every case here is one that actually broke a real seed run, or would have.

THE CRASH THIS EXISTS FOR

`nfl.import_injuries` concatenates one parquet per season WITHOUT
ignore_index, so index labels repeat: 0, 1, 2 ... then 0, 1, 2 again. The
first version of load_injuries deduplicated, then looked the surviving rows
back up with `injuries.loc[df.index]` to compute the backtest-safety flag.
With duplicate labels `.loc` EXPANDS rather than selects - 6,501 rows
requested came back as 7,367 - and the failure surfaced as a length mismatch
on an unrelated assignment, hundreds of lines from its cause:

    ValueError: Length of values (7367) does not match length of index (6501)

Fixed by resetting the index on arrival and computing safety on the full frame
BEFORE deduplicating, so the two are aligned by construction rather than by a
lookup that has to be right.

THE SILENT ONE

The 2026 file omits `date_modified` entirely, while 2022-2025 carry it. Seed
the modern seasons alone and the column is absent from the whole frame, so
every row is marked backtest-unsafe and every backtest silently sees no injury
data at all - while the app carries on working, because live reads ignore the
flag. Seeding all seasons together keeps the column, so only the genuinely
untimestamped rows are held back.

What must hold:
  1. a duplicated index does not crash, and does not inflate the row count;
  2. several updates for one player-week collapse to the LAST word;
  3. rows timestamped before kickoff are safe; at/after kickoff are not;
  4. rows with no timestamp are NOT safe - the convenient default would
     readmit the whole leakage risk on a quarter of the data;
  5. a feed missing date_modified entirely degrades to all-unsafe rather
     than raising, and says so;
  6. a feed that cannot be joined is skipped rather than seeded as dead rows.
"""
import os
import sys
import tempfile
import types
from datetime import datetime, timezone

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

_fake = types.ModuleType("nfl_data_py")
sys.modules["nfl_data_py"] = _fake

import pandas as pd  # noqa: E402
from sqlalchemy import text  # noqa: E402

from database.base import Base  # noqa: E402
from database.db_updater import engine  # noqa: E402
import football.models  # noqa: F401,E402  - needed for create_all
import database.data_seeder as S  # noqa: E402

Base.metadata.create_all(engine)

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def truthy(name, got):
    (PASS if got else FAIL).append((name, got, "truthy"))


KICKOFF = {s: datetime(s, 9, 8, 17, 0, tzinfo=timezone.utc)
           for s in (2024, 2025, 2026)}
GAMES = pd.DataFrame([{"season": s, "week": 1, "gameday": k}
                      for s, k in KICKOFF.items()])


def row(pid, season, status, modified=None, with_ts=True):
    r = {"gsis_id": pid, "season": season, "week": 1, "team": "AAA",
         "position": "WR", "report_status": status,
         "practice_status": "Limited", "report_primary_injury": "Ankle"}
    if with_ts:
        r["date_modified"] = modified
    return r


def seed(frame, years=(2024, 2025, 2026)):
    with engine.begin() as c:
        c.execute(text("DELETE FROM nfl_injuries"))
    _fake.import_injuries = lambda _y: frame
    return S.load_injuries(list(years), GAMES)


def q(sql):
    with engine.connect() as c:
        return c.execute(text(sql)).fetchall()


# ---------------------------------------------------------------------------
# 1. The duplicate-index crash
# ---------------------------------------------------------------------------
print("1. duplicate index from concatenated per-season parquets")

before = datetime(2024, 9, 5, tzinfo=timezone.utc)
after = datetime(2024, 9, 8, 20, 30, tzinfo=timezone.utc)


def season_block(season):
    """One season's frame, indexed from 0 - exactly as the real feed is."""
    return pd.DataFrame([
        row(f"p{i}", season, "Questionable",
            datetime(season, 9, 5, tzinfo=timezone.utc))
        for i in range(5)
    ])


feed = pd.concat([season_block(2024), season_block(2025)])
truthy("the fixture really does have a duplicated index",
       feed.index.duplicated().any())

n = seed(feed, years=(2024, 2025))
check("no crash, and the row count is the input count", n, 10)
check("ten rows landed", len(q("SELECT 1 FROM nfl_injuries")), 10)


# ---------------------------------------------------------------------------
# 2. Several updates for one player-week collapse to the last
# ---------------------------------------------------------------------------
# A Friday "Questionable" becomes a Sunday "Out". Keeping both would double
# count the player and leave which one a projection reads to row order.
print("2. one row per player-week, last word wins")

n = seed(pd.DataFrame([
    row("p1", 2024, "Questionable", datetime(2024, 9, 5, tzinfo=timezone.utc)),
    row("p1", 2024, "Out", datetime(2024, 9, 7, tzinfo=timezone.utc)),
    row("p2", 2024, "Questionable", before),
]), years=(2024,))
check("three updates become two player-weeks", n, 2)
check("the LATER designation is the one kept",
      q("SELECT report_status FROM nfl_injuries WHERE player_id='p1'")[0][0],
      "Out")


# ---------------------------------------------------------------------------
# 3 & 4. The leakage flag
# ---------------------------------------------------------------------------
# A status modified after kickoff may describe what happened IN the game
# ("left with a hamstring injury"). Reading that during a backtest leaks the
# outcome into the prediction.
print("3. backtest-safety flag")

seed(pd.DataFrame([
    row("safe", 2024, "Questionable", before),
    row("leaky", 2024, "Out", after),
    row("untimed", 2024, "Questionable", None),
]), years=(2024,))

flags = dict(q("SELECT player_id, as_of_safe FROM nfl_injuries"))
check("modified before kickoff -> safe", bool(flags["safe"]), True)
check("modified AFTER kickoff -> not safe", bool(flags["leaky"]), False)
# The convenient default would be to trust these. 25.8% of the real feed has
# no timestamp, so trusting them readmits the whole risk on a quarter of it.
check("no timestamp -> not safe", bool(flags["untimed"]), False)


# ---------------------------------------------------------------------------
# 5. A feed with no date_modified column at all
# ---------------------------------------------------------------------------
# What the 2026 file actually does. Must degrade, not raise - and must say so,
# because the app keeps working while every backtest goes blind.
print("4. feed missing date_modified entirely (the 2026 case)")

n = seed(pd.DataFrame([row("a", 2026, "Questionable", with_ts=False),
                       row("b", 2026, "Out", with_ts=False)]),
         years=(2026,))
check("it still seeds", n, 2)
check("but nothing is backtest-safe",
      [bool(r[0]) for r in q("SELECT as_of_safe FROM nfl_injuries")],
      [False, False])

# A schedule with no kickoff column is the mirror image and must behave the
# same way rather than raising.
_fake.import_injuries = lambda _y: pd.DataFrame(
    [row("a", 2024, "Questionable", before)])
with engine.begin() as c:
    c.execute(text("DELETE FROM nfl_injuries"))
try:
    S.load_injuries([2024], pd.DataFrame([{"season": 2024, "week": 1}]))
    check("a schedule with no kickoff column does not raise",
          [bool(r[0]) for r in q("SELECT as_of_safe FROM nfl_injuries")],
          [False])
except Exception as e:  # noqa: BLE001
    FAIL.append(("a schedule with no kickoff column does not raise",
                 f"{type(e).__name__}: {e}", "no exception"))


# ---------------------------------------------------------------------------
# 6. Unusable feeds are skipped, not seeded
# ---------------------------------------------------------------------------
# A feed that cannot be joined to players is worse than no feed: it looks
# present and does nothing.
print("5. unusable feeds")

check("a feed with no gsis_id is skipped",
      seed(pd.DataFrame([{"season": 2024, "week": 1,
                          "report_status": "Out"}]), years=(2024,)), 0)
check("an empty feed is skipped", seed(pd.DataFrame(), years=(2024,)), 0)


def _raise(_y):
    raise RuntimeError("nflverse 404")


_fake.import_injuries = _raise
try:
    check("an unavailable feed returns 0 rather than failing the seed",
          S.load_injuries([2024], GAMES), 0)
except Exception as e:  # noqa: BLE001
    FAIL.append(("an unavailable feed returns 0",
                 f"{type(e).__name__}: {e}", "no exception"))


# ---------------------------------------------------------------------------
# 7. Daily refresh: upsert, and report what changed
# ---------------------------------------------------------------------------
# The refresh went from weekly to daily (plus injury-only evening runs)
# because injury reports change through the week. Each run must UPDATE the
# existing player-week rather than duplicate it, and must say what it changed.
# That log is how we'll find out whether the extra runs ever catch anything.
print("6. upsert + change report")

with engine.begin() as c:
    c.execute(text("DELETE FROM nfl_injuries"))
    c.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_nfl_injuries "
                   "ON nfl_injuries (player_id, season, week)"))

wed = pd.DataFrame([row("a", 2026, "Questionable", with_ts=False),
                    row("b", 2026, None, with_ts=False)])
_fake.import_injuries = lambda _y: wed
S.load_injuries([2026], GAMES, upsert=True)

fri = pd.DataFrame([row("a", 2026, "Out", with_ts=False),            # downgraded
                    row("b", 2026, "Questionable", with_ts=False),   # newly listed
                    row("c", 2026, "Doubtful", with_ts=False)])      # new player
# load_injuries renames the feed's columns before diffing; do the same here so
# this exercises the exact frame shape the production call passes in.
fri_rows = fri.rename(columns={"gsis_id": "player_id"})
before = S._current_designations(fri_rows)
changes = S.diff_designations(before, fri_rows)
check("Questionable -> Out is reported as a change",
      any(k[0] == "a" and o == "Questionable" and n == "Out" for k, o, n in changes), True)
check("blank -> Questionable is reported", any(k[0] == "b" and n == "Questionable"
                                                for k, o, n in changes), True)
check("a newly listed player is reported", any(k[0] == "c" and o is None
                                                for k, o, n in changes), True)
check("exactly three changes", len(changes), 3)

_fake.import_injuries = lambda _y: fri
S.load_injuries([2026], GAMES, upsert=True)
check("upsert UPDATES the player-week rather than duplicating it",
      q("SELECT COUNT(*) FROM nfl_injuries WHERE player_id='a'")[0][0], 1)
check("and the latest status wins",
      q("SELECT report_status FROM nfl_injuries WHERE player_id='a'")[0][0], "Out")

same = S.diff_designations(S._current_designations(fri_rows), fri_rows)
check("an unchanged report reports no changes (so a quiet run reads as quiet)", same, [])



# ---------------------------------------------------------------------------
# 7. Per-team kickoff, date AND time (fixed 5 Nov 2026)
# ---------------------------------------------------------------------------
# The old rule used ONE kickoff per week - the week's first game date at
# midnight UTC (a Thursday) - so Friday's final report for Sunday games was
# "after kickoff" and ~95% of real designations were unusable in backtests.
print("7. per-team kickoff")
with engine.begin() as c:
    c.execute(text("DELETE FROM nfl_injuries"))
SCHED = pd.DataFrame([
    {"season": 2024, "week": 5, "gameday": "2024-10-03", "gametime": "20:15", "home_team": "ATL", "away_team": "TB"},
    {"season": 2024, "week": 5, "gameday": "2024-10-06", "gametime": "13:00", "home_team": "CIN", "away_team": "BAL"},
    {"season": 2024, "week": 5, "gameday": "2024-10-06", "gametime": "16:25", "home_team": "SF", "away_team": "LA"},
])
fri = datetime(2024, 10, 4, 20, 0, tzinfo=timezone.utc)          # Friday's final report
sun_late = datetime(2024, 10, 6, 21, 0, tzinfo=timezone.utc)     # after a 1pm ET kickoff
frame = pd.DataFrame([
    {**row("sun", 2024, "Out", fri), "week": 5, "team": "CIN"},
    {**row("thu", 2024, "Out", fri), "week": 5, "team": "ATL"},
    {**row("ram", 2024, "Doubtful", fri), "week": 5, "team": "LA"},     # "LA" in both feeds, mapped alike
    {**row("edit", 2024, "Out", fri), "week": 5, "team": "BAL"},
    {**row("edit", 2024, "Questionable", sun_late), "week": 5, "team": "BAL"},
])
_fake.import_injuries = lambda _y: frame
S.load_injuries([2024], SCHED)
flags = dict(q("SELECT player_id, as_of_safe FROM nfl_injuries"))
check("Friday's report for a Sunday game is pre-game", bool(flags["sun"]), True)
check("the same Friday report for a Thursday game is not", bool(flags["thu"]), False)
check("team codes normalised on both sides (LA -> LAR)", bool(flags["ram"]), True)
check("a post-kickoff edit doesn't replace the pre-game word",
      (q("SELECT report_status FROM nfl_injuries WHERE player_id='edit'")[0][0], bool(flags["edit"])), ("Out", True))

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
