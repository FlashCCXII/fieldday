"""
The injury probe must be able to find signal AND to reject non-signal.

Background: six model changes in a row have measured as noise. The response
was to stop building first and measure first - analysis/probe_injuries.py
exists to answer "is there a raw effect here?" before any adjustment is
written. But a measuring instrument that always says "no signal" would look
exactly like the last six results while being broken, and nothing downstream
would catch it. The probe is now load-bearing for a go/no-go decision, so it
needs its own test.

The trap this guards against is one-sided validation. A test that only plants
signal and checks the probe finds it would pass on a probe that says REAL for
everything. A test that only plants noise would pass on a probe that says
noise for everything - which is the more dangerous failure here, because it
agrees with the prior and would be believed.

So both are planted in the same fixture, and both verdicts are asserted:

  * one designation with production suppressed to 55% of the player's own
    mean, which must come back REAL and near 0.55;
  * one designation with production untouched, which must come back `noise`
    and near 1.00.

Also checked: the join and coverage arithmetic in sections B and C, since a
wrong denominator there would misstate the feature's ceiling - the number the
build/don't-build call rests on.

No network. The feed is a synthetic DataFrame shaped like import_injuries, so
this runs in CI without reaching nflverse.
"""
import os
import random
import statistics
import sys
import tempfile
import types
from collections import defaultdict
from datetime import date

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

import pandas as pd  # noqa: E402

from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import (  # noqa: E402
    NFLGame,
    NFLPlayer,
    NFLPlayerGameStats,
    NFLTeam,
)

import analysis.probe_injuries as P  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, f"{want} +/- {tol}"))


def truthy(name, got):
    (PASS if got else FAIL).append((name, got, "truthy"))


# ---------------------------------------------------------------------------
# Fixture: 40 players x 14 weeks, with two planted designations.
# ---------------------------------------------------------------------------
SUPPRESSION = 0.55          # what the "Questionable" group actually loses
N_PLAYERS, N_WEEKS = 40, 14
FLAGGED_WEEK = 5            # every 5th week carries a designation

random.seed(4)
Base.metadata.create_all(engine)
session = SessionLocal()
session.add_all([NFLTeam(team_abbr="AAA", team_name="A"),
                 NFLTeam(team_abbr="BBB", team_name="B")])

players = [f"00-00000{i:02d}" for i in range(N_PLAYERS)]
for i, pid in enumerate(players):
    session.add(NFLPlayer(id=pid, display_name=f"P{i}", position="WR",
                          team_abbr="AAA"))

game_ids = {}
for wk in range(1, N_WEEKS + 1):
    session.add(NFLGame(id=wk, game_id_str=f"2024_{wk}", season=2024, week=wk,
                        game_date=date(2024, 9, 1), home_team_abbr="AAA",
                        away_team_abbr="BBB", home_score=20, away_score=17))
    game_ids[wk] = wk
session.commit()

# Two groups, same flagging pattern, different underlying truth. Group sizes
# are equal so a difference in the verdicts cannot come from sample size.
inj_rows, suppressed = [], set()
for i, pid in enumerate(players):
    for wk in range(1, N_WEEKS + 1):
        if wk % FLAGGED_WEEK:
            continue
        if i < 12:
            inj_rows.append(dict(season=2024, week=wk, gsis_id=pid, team="AAA",
                                 report_status="Questionable", full_name=f"P{i}",
                                 position="WR", report_primary_injury="Hamstring"))
            suppressed.add((pid, wk))
        elif i < 24:
            inj_rows.append(dict(season=2024, week=wk, gsis_id=pid, team="AAA",
                                 report_status="Full Participation",
                                 full_name=f"P{i}", position="WR",
                                 report_primary_injury="Rest"))

for pid in players:
    for wk in range(1, N_WEEKS + 1):
        factor = SUPPRESSION if (pid, wk) in suppressed else 1.0
        session.add(NFLPlayerGameStats(
            player_id=pid, game_id=game_ids[wk],
            receiving_yards=70.0 * factor * random.uniform(0.8, 1.2),
            rushing_yards=0, passing_yards=0))
session.commit()
session.close()

feed = pd.DataFrame(inj_rows)


# ---------------------------------------------------------------------------
# 1. The status column is located, whatever it is called.
# ---------------------------------------------------------------------------
print("1. designation column detection")
check("finds report_status", P._status_column(feed), "report_status")
check("falls back to game_status",
      P._status_column(pd.DataFrame({"game_status": ["Out"]})), "game_status")
check("returns None when there is no designation at all",
      P._status_column(pd.DataFrame({"season": [2024]})), None)


# ---------------------------------------------------------------------------
# 2. Section D finds the planted signal and rejects the planted non-signal.
# ---------------------------------------------------------------------------
# Recomputed here the way probe_against_db does, so the assertions are on the
# same arithmetic the printed table comes from.
print("\n2. two-sided detection")

from sqlalchemy import select  # noqa: E402

s2 = SessionLocal()
rows = s2.execute(
    select(NFLPlayerGameStats.player_id, NFLGame.season, NFLGame.week,
           NFLPlayerGameStats.receiving_yards, NFLPlayerGameStats.rushing_yards,
           NFLPlayerGameStats.passing_yards)
    .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
    .where(NFLGame.season.in_([2024]))
).all()
s2.close()

status_lookup = {(r.gsis_id, int(r.season), int(r.week)): r.report_status
                 for r in feed.itertuples()}
per_player = defaultdict(list)
for pid, s, w, rec, rush, pas in rows:
    per_player[(pid, int(s))].append((int(w), rec or 0, rush or 0, pas or 0))

ratios = defaultdict(list)
for (pid, s), games_ in per_player.items():
    if len(games_) < 4:
        continue
    for w, rec, rush, pas in games_:
        st = status_lookup.get((pid, s, w))
        if not st:
            continue
        others = [g for g in games_ if g[0] != w]
        if len(others) < 3:
            continue
        base = statistics.mean(g[1] for g in others)
        if base >= 10:
            ratios[st].append(rec / base)

for st in ("Questionable", "Full Participation"):
    vals = ratios[st]
    m = statistics.mean(vals)
    se = statistics.pstdev(vals) / (len(vals) ** 0.5)
    sigma = abs(m - 1.0) / se
    print(f"   {st:<22} n={len(vals):>3}  ratio {m:.3f} +/-{se:.3f}  {sigma:>5.1f} sigma")

q_m = statistics.mean(ratios["Questionable"])
q_se = statistics.pstdev(ratios["Questionable"]) / (len(ratios["Questionable"]) ** 0.5)
f_m = statistics.mean(ratios["Full Participation"])
f_se = statistics.pstdev(ratios["Full Participation"]) / (len(ratios["Full Participation"]) ** 0.5)

# The suppressed group. The measured ratio must recover the planted factor -
# not merely be "below 1", which a biased estimator would also satisfy.
close("suppressed group recovers the planted factor", q_m, SUPPRESSION, 0.06)
truthy("suppressed group is flagged REAL (>3 sigma)", abs(q_m - 1.0) / q_se > 3)

# The untouched group. This is the assertion that stops a probe which calls
# everything REAL from passing.
close("untouched group measures at ~1.00", f_m, 1.0, 0.06)
truthy("untouched group is NOT flagged (<2 sigma)", abs(f_m - 1.0) / f_se < 2)

# And the two must be clearly distinguishable from each other, not merely on
# opposite sides of an arbitrary line.
truthy("the two groups separate by a wide margin", f_m - q_m > 0.3)


# ---------------------------------------------------------------------------
# 3. Coverage arithmetic - the number the go/no-go call rests on.
# ---------------------------------------------------------------------------
# Every 5th of 14 weeks is flagged (weeks 5 and 10) for 24 of 40 players:
# 2 * 24 = 48 flagged rows out of 40 * 14 = 560, i.e. 8.57%.
print("\n3. coverage arithmetic")
flag_keys = {(r.gsis_id, int(r.season), int(r.week)) for r in feed.itertuples()}
hits = sum(1 for pid, s, w, *_ in rows if (pid, int(s), int(w)) in flag_keys)
print(f"   flagged {hits} of {len(rows)} player-games  "
      f"({hits / len(rows) * 100:.1f}%)")
check("player-game row count", len(rows), N_PLAYERS * N_WEEKS)
check("flagged row count", hits, 48)
close("flagged share", hits / len(rows) * 100, 8.57, 0.01)

# A player-week with no designation must not be counted as flagged - an
# over-broad join here would inflate the ceiling and justify a build that the
# real coverage does not support.
check("unflagged weeks are not counted",
      sum(1 for pid, s, w, *_ in rows
          if w % FLAGGED_WEEK == 0 and (pid, int(s), int(w)) not in flag_keys),
      # 16 players carry no designation at all, across 2 flagged weeks
      (N_PLAYERS - 24) * 2)


# ---------------------------------------------------------------------------
# 4. The whole section runs end to end without raising.
# ---------------------------------------------------------------------------
# The probe's own code path, not a re-implementation. Output is suppressed;
# what is being asserted is that it completes against a real session.
print("\n4. probe_against_db runs end to end")
import contextlib  # noqa: E402
import io  # noqa: E402

buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        P.probe_against_db(feed, [2024])
    out = buf.getvalue()
    truthy("completes without raising", True)
    truthy("prints the REAL verdict for the suppressed group",
           "Questionable" in out and "REAL" in out)
    truthy("prints a noise verdict for the untouched group",
           "Full Participation" in out and "noise" in out)
    truthy("reports the join rate", "joinable" in out)
    truthy("reports the coverage ceiling", "carrying a designation" in out)
except Exception as e:  # noqa: BLE001
    FAIL.append(("probe_against_db runs end to end", f"{type(e).__name__}: {e}", "no exception"))

# A feed with no designation column must return quietly rather than raise -
# that is a legitimate outcome of pointing the probe at a changed upstream.
buf2 = io.StringIO()
try:
    with contextlib.redirect_stdout(buf2):
        P.probe_against_db(pd.DataFrame({"season": [2024], "week": [1]}), [2024])
    truthy("a feed with no designation column returns quietly",
           "skipping" in buf2.getvalue())
except Exception as e:  # noqa: BLE001
    FAIL.append(("no-designation feed returns quietly",
                 f"{type(e).__name__}: {e}", "no exception"))


print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
