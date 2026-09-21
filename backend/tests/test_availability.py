"""
The availability layer: injury designations reaching projections and Top Picks.

Background: the first model input in six attempts that was measured BEFORE it
was built. Questionable players who still played produced at 0.907 +/- 0.026
of their own season mean (3.56 sigma, n=1033, receiving and rushing agreeing
to within 0.004). Separately, 4,572 `Out` designations across 2022-2025
produced zero box-score lines.

Those two facts get opposite treatments, and conflating them is the main thing
this file guards:

    Questionable  ->  a MULTIPLIER on the projected mean
    Out/Doubtful  ->  a FILTER; the projection is never adjusted, because
                      scaling a number for a player who will not play is
                      pretending to know what he would have done

What must hold:
  1. w_availability=0 is BIT-IDENTICAL to not having the feature - otherwise
     the sweep baseline is dishonest and every comparison against it is too;
  2. the factor lands on the markets it was measured on, and nowhere else
     (passing is excluded on purpose: n=56, ratio 1.091, wrong direction);
  3. Out/Doubtful do NOT scale the projection but DO set is_unavailable;
  4. the backtest cannot read a designation timestamped after kickoff;
  5. the flag survives Pydantic - the layer is useless if the API drops it;
  6. composites carry the flag, or a ruled-out player is filtered from
     RECEIVING_YARDS while still surfacing on RUSH_REC_YARDS;
  7. the filter FAILS CLOSED in the one way that matters most: an empty
     injury table must leave everyone available (fails open) and the test
     says so out loud, because that is the silent-inert failure this project
     keeps hitting.
"""
import os
import sys
import tempfile
import types
from datetime import date, datetime, timezone

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from core.availability import (  # noqa: E402
    DIMINISHED_MARKETS,
    QUESTIONABLE_FACTOR,
    availability_factor,
    is_unavailable,
)
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import (  # noqa: E402
    NFLGame,
    NFLInjury,
    NFLPlayer,
    NFLPlayerGameStats,
    NFLTeam,
)
from football.projection_engine import (  # noqa: E402
    NFLProjectionConfig,
    get_nfl_player_projection,
    project_nfl_composite_stat,
    project_nfl_player_stat,
)

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, f"{want} +/- {tol}"))


def truthy(name, got):
    (PASS if got else FAIL).append((name, got, "truthy"))


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------
PLAYED_WEEKS = 10
GAME_DATE = date(2025, 11, 16)
KICKOFF = datetime(2025, 11, 16, 18, 0, tzinfo=timezone.utc)

Base.metadata.create_all(engine)
s = SessionLocal()
s.add_all([NFLTeam(id=1, team_abbr="AAA", team_name="A"),
           NFLTeam(id=2, team_abbr="BBB", team_name="B")])
s.add(NFLPlayer(id="p1", display_name="WR One", position="WR", team_abbr="AAA"))
for w in range(1, PLAYED_WEEKS + 1):
    s.add(NFLGame(id=w, game_id_str=f"g{w}", season=2025, week=w,
                  game_date=date(2025, 9, w), home_team_abbr="AAA",
                  away_team_abbr="BBB", home_score=20, away_score=17))
    s.add(NFLPlayerGameStats(player_id="p1", game_id=w, receiving_yards=80.0,
                             rushing_yards=20.0, passing_yards=0.0,
                             team_abbr="AAA"))
# The fixture being projected, deliberately unplayed.
s.add(NFLGame(id=99, game_id_str="g99", season=2025, week=11,
              game_date=GAME_DATE, home_team_abbr="AAA", away_team_abbr="BBB",
              home_score=None, away_score=None))
s.commit()


def project(stat="receiving_yards", weight=1.0, as_of=None):
    return project_nfl_player_stat(
        s, "p1", 2, stat, True, as_of,
        NFLProjectionConfig(w_availability=weight))


def set_status(status, as_of_safe=True):
    s.query(NFLInjury).delete()
    if status is not None:
        s.add(NFLInjury(player_id="p1", season=2025, week=11,
                        report_status=status, as_of_safe=as_of_safe))
    s.commit()


# ---------------------------------------------------------------------------
# 1. The pure function
# ---------------------------------------------------------------------------
print("1. availability_factor")

# The identity property. Written as an exact equality, not approximate: the
# sweep's baseline must be bit-identical to the feature being absent, or every
# measured delta against it carries a floating-point offset of unknown sign.
check("weight 0 is EXACTLY 1.0",
      availability_factor("Questionable", "RECEIVING_YARDS", 0.0), 1.0)
check("weight 1 is the measured factor",
      availability_factor("Questionable", "RECEIVING_YARDS", 1.0),
      QUESTIONABLE_FACTOR)
close("weight 0.5 interpolates linearly",
      availability_factor("Questionable", "RECEIVING_YARDS", 0.5),
      1.0 + 0.5 * (QUESTIONABLE_FACTOR - 1.0), 1e-12)

check("no status is the identity",
      availability_factor(None, "RECEIVING_YARDS", 1.0), 1.0)
check("empty status is the identity",
      availability_factor("", "RECEIVING_YARDS", 1.0), 1.0)
check("whitespace is tolerated",
      availability_factor("  Questionable  ", "RECEIVING_YARDS", 1.0),
      QUESTIONABLE_FACTOR)

# Passing is excluded deliberately. If someone later adds it to
# DIMINISHED_MARKETS without new data, this fails and asks them to justify it.
check("PASSING_YARDS is NOT adjusted (n=56, ratio 1.091, wrong direction)",
      availability_factor("Questionable", "PASSING_YARDS", 1.0), 1.0)
truthy("PASSING_YARDS is absent from DIMINISHED_MARKETS",
       "PASSING_YARDS" not in DIMINISHED_MARKETS)

# Out and Doubtful must NOT scale. Availability is a filter.
for status in ("Out", "Doubtful"):
    check(f"{status} does not scale the projection",
          availability_factor(status, "RECEIVING_YARDS", 1.0), 1.0)
    truthy(f"{status} reads as unavailable", is_unavailable(status))
check("Questionable is NOT unavailable - he is expected to play",
      is_unavailable("Questionable"), False)
check("None is not unavailable", is_unavailable(None), False)


# ---------------------------------------------------------------------------
# 2. Through the engine
# ---------------------------------------------------------------------------
print("2. through project_nfl_player_stat")

set_status(None)
baseline = project()["projected"]
truthy("baseline projects something", baseline > 0)

set_status("Questionable")
q = project()
close("Questionable scales the mean by the measured factor",
      q["projected"] / baseline, QUESTIONABLE_FACTOR, 1e-9)
check("and reports the status", q["availability_status"], "Questionable")
check("and is not marked unavailable", q["is_unavailable"], False)

# The identity, end to end. This is the assertion that keeps the sweep honest.
check("w_availability=0 is bit-identical to no feature",
      project(weight=0.0)["projected"], baseline)

set_status("Out")
o = project()
check("Out leaves the projection untouched", o["projected"], baseline)
truthy("Out sets is_unavailable", o["is_unavailable"])

set_status("Doubtful")
truthy("Doubtful sets is_unavailable", project()["is_unavailable"])

set_status("Questionable")
check("passing is untouched through the engine too",
      project(stat="passing_yards")["availability_multiplier"], 1.0)


# ---------------------------------------------------------------------------
# 2b. The SHIPPED default, and the filter surviving it
# ---------------------------------------------------------------------------
# w_availability ships at 0.0 because the multiplier failed its walk-forward
# test (fit 2022-23 gave 0.867; test 2024-25 gave 0.958 with a CI including
# 1.0). The filter is NOT a model parameter and must keep working anyway.
#
# This is the assertion that matters most in this file. Both the status
# lookup and the multiplier were originally behind `if config.w_availability`,
# so setting the weight to zero would have silently returned False from
# is_unavailable for every ruled-out player - and Top Picks would have gone
# back to recommending them with nothing in the output saying why.
print("2b. shipped default")

check("w_availability ships at 0.0 - the multiplier is OFF",
      NFLProjectionConfig().w_availability, 0.0)

set_status("Questionable")
shipped = project_nfl_player_stat(s, "p1", 2, "receiving_yards", True, None,
                                  NFLProjectionConfig())
check("so a Questionable projection is unchanged",
      shipped["projected"], baseline)
check("...but the status is still reported for the UI",
      shipped["availability_status"], "Questionable")

set_status("Out")
shipped_out = project_nfl_player_stat(s, "p1", 2, "receiving_yards", True,
                                      None, NFLProjectionConfig())
truthy("AND is_unavailable still fires at the shipped weight",
       shipped_out["is_unavailable"])
check("with the projection left alone", shipped_out["projected"], baseline)

# Explicitly at zero, not just at the default, so this keeps holding if the
# default ever changes.
zero = project_nfl_player_stat(s, "p1", 2, "receiving_yards", True, None,
                               NFLProjectionConfig(w_availability=0.0))
truthy("the filter is independent of the weight, at w=0 exactly",
       zero["is_unavailable"])


# ---------------------------------------------------------------------------
# 3. Backtest leakage
# ---------------------------------------------------------------------------
# The trap: a status modified AFTER kickoff may describe what happened in the
# game. Reading it during a backtest leaks the outcome into the prediction,
# and the result looks excellent while meaning nothing. This project has had
# one column of exactly that shape already (`total`, the final combined score,
# sitting next to `total_line`, the posted line).
print("3. backtest leakage guard")

set_status("Questionable", as_of_safe=True)
close("a backtest READS a row marked safe",
      project(as_of=GAME_DATE)["projected"] / baseline,
      QUESTIONABLE_FACTOR, 1e-9)

set_status("Questionable", as_of_safe=False)
check("a backtest IGNORES a row marked unsafe",
      project(as_of=GAME_DATE)["projected"], baseline)
check("...and reports no status for it",
      project(as_of=GAME_DATE)["availability_status"], None)

# Live use must still see the unsafe row: as_of is None, the game has not been
# played, and every report is pre-game by definition. Being strict here would
# discard a quarter of the feed for no reason.
close("LIVE use still reads it (no game has been played yet)",
      project(as_of=None)["projected"] / baseline, QUESTIONABLE_FACTOR, 1e-9)


# ---------------------------------------------------------------------------
# 4. It survives Pydantic
# ---------------------------------------------------------------------------
# NFLPlayerAnalysis is a BaseModel, which DROPS unknown keys silently. The
# engine could set these fields, this file could assert on the engine's dict,
# and the API could still serve None to every caller with nothing reporting a
# problem. That is exactly how `yards_allowed` stayed empty for months.
print("4. survives the response schema")

set_status("Out")
resp = get_nfl_player_projection(s, "p1", 2, "RECEIVING_YARDS", True)
truthy("the response carries is_unavailable",
       getattr(resp.analysis, "is_unavailable", None) is True)
check("the response carries the status",
      getattr(resp.analysis, "availability_status", None), "Out")

set_status(None)
resp_clean = get_nfl_player_projection(s, "p1", 2, "RECEIVING_YARDS", True)
check("no designation serialises as not-unavailable",
      resp_clean.analysis.is_unavailable, False)
check("and a null status", resp_clean.analysis.availability_status, None)


# ---------------------------------------------------------------------------
# 5. Composites carry the flag
# ---------------------------------------------------------------------------
# Top Picks filters on is_unavailable. If a composite drops it, a ruled-out
# player is filtered from RECEIVING_YARDS and still recommended on
# RUSH_REC_YARDS - a partial fix that looks like a working one.
print("5. composites")

set_status("Out")
comp = project_nfl_composite_stat(s, "p1", 2, "RUSH_REC_YARDS", True, None,
                                  NFLProjectionConfig())
truthy("composite reports is_unavailable", comp["is_unavailable"])
check("composite reports the status", comp["availability_status"], "Out")

# The weight is passed EXPLICITLY here, because the shipped default is 0.0.
# This is testing the propagation mechanism, not the shipped state - if the
# out-of-sample evidence ever turns around, this is what has to still work.
on = NFLProjectionConfig(w_availability=1.0)
set_status("Questionable")
comp_q = project_nfl_composite_stat(s, "p1", 2, "RUSH_REC_YARDS", True, None, on)
set_status(None)
comp_base = project_nfl_composite_stat(s, "p1", 2, "RUSH_REC_YARDS", True, None, on)
# Both components are adjusted, so the sum carries the factor exactly once.
close("composite inherits the factor through its components",
      comp_q["projected"] / comp_base["projected"], QUESTIONABLE_FACTOR, 1e-9)

# And at the shipped weight the composite must be untouched while still
# carrying the flag - the same separation as the single-stat path.
set_status("Out")
comp_shipped = project_nfl_composite_stat(s, "p1", 2, "RUSH_REC_YARDS", True,
                                          None, NFLProjectionConfig())
truthy("composite reports is_unavailable at the shipped weight too",
       comp_shipped["is_unavailable"])


# ---------------------------------------------------------------------------
# 6. The fail-open property, stated explicitly
# ---------------------------------------------------------------------------
# Not a bug to fix here - an empty table SHOULD leave players available, since
# the alternative is hiding everyone whenever the feed breaks. But it means
# "no injury rows" and "nobody is injured" are indistinguishable downstream,
# which is why verify_seed.py warns on an empty nfl_injuries table. Asserted
# so the property is deliberate and documented rather than incidental.
print("6. fail-open behaviour is deliberate")

s.query(NFLInjury).delete()
s.commit()
empty = project()
check("an empty injury table leaves the projection unchanged",
      empty["projected"], baseline)
check("and reports nobody as unavailable", empty["is_unavailable"], False)
print("   (verify_seed.py warns on an empty nfl_injuries table precisely "
      "because\n    this failure is invisible from the projection alone)")


print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
s.close()
sys.exit(1 if FAIL else 0)
