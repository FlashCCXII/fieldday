"""
Composite and binary NFL markets.

Three kinds of market now exist beyond the raw columns, and they need
different machinery:

  RATE       completion % - a ratio (tested in test_rate_stats.py)
  COMPOSITE  rush+rec yards, pass+rush yards, kicking points, fantasy score
             - a weighted SUM of projected columns
  COUNT      anytime TD - a small integer count, modelled with a Poisson
             so the line SCALES: over 0.5 is anytime, over 1.5 is two
             or more. The Gamma used elsewhere is continuous and would
             assign probability to 1.4 touchdowns.

The two things most likely to go wrong, and pinned here:

  1. Components are projected SEPARATELY and then added. Summing the raw
     per-game values first and projecting the total would discard each
     component's own recency decay, role weighting and opponent adjustment.

  2. The sd is NOT the sum of the sds, and not the root-sum-of-squares
     either. Components are correlated - a player's lines move together
     because they all depend on how much he plays - so the combined sd sits
     between those two bounds.
"""
import math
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
from football.projection_engine import (
    NFL_ANYTIME_TD,
    NFL_COMPOSITE_CORRELATION,
    NFL_COMPOSITE_STATS,
    get_nfl_player_projection,
    is_binary_stat,
    is_composite_stat,
    nfl_anytime_td_probability,
    nfl_td_probability,
    poisson_over,
    nfl_props_for_position,
    project_nfl_composite_stat,
    project_nfl_player_stat,
)
from core.bet_resolution import resolve_bet
from core.models import Bet, BetDirection, BetStatus, Sport, User

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, f"{want} +/- {tol}"))


# --- A dual-threat back and a kicker ----------------------------------------
db.add_all([
    NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
    NFLTeam(id=2, team_abbr="DEN", team_name="Broncos"),
    NFLPlayer(id="rb1", display_name="Dual Threat", position="RB", team_abbr="KC"),
    NFLPlayer(id="k1", display_name="Test Kicker", position="K", team_abbr="KC"),
    NFLPlayer(id="rb2", display_name="Never Scores", position="RB", team_abbr="KC"),
    User(id=1, email="t@example.com"),
])
for i in range(10):
    gid = 700 + i
    db.add(NFLGame(id=gid, game_id_str=f"g{i}", season=2026, week=i + 1,
                   game_date=date(2026, 9, 10) + timedelta(days=i * 7),
                   home_team_abbr="KC", away_team_abbr="DEN",
                   home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="rb1", game_id=gid, team_abbr="KC",
                              rushing_yards=70.0, rushing_attempts=15,
                              receiving_yards=30.0, receptions=4, targets=5,
                              rushing_tds=1, receiving_tds=0, offense_snaps=45))
    db.add(NFLPlayerGameStats(player_id="k1", game_id=gid, team_abbr="KC",
                              field_goals_made=2, field_goals_attempted=3,
                              extra_points_made=3, offense_snaps=0))
    db.add(NFLPlayerGameStats(player_id="rb2", game_id=gid, team_abbr="KC",
                              rushing_yards=40.0, rushing_attempts=10,
                              rushing_tds=0, receiving_tds=0, offense_snaps=25))
# The game the bets are on.
db.add(NFLGame(id=800, game_id_str="settle", season=2026, week=11,
               game_date=date(2026, 11, 22), home_team_abbr="KC",
               away_team_abbr="DEN", home_score=27, away_score=20))
db.add(NFLPlayerGameStats(player_id="rb1", game_id=800, team_abbr="KC",
                          rushing_yards=88.0, receiving_yards=42.0, receptions=5,
                          rushing_tds=1, receiving_tds=0, offense_snaps=48))
db.add(NFLPlayerGameStats(player_id="k1", game_id=800, team_abbr="KC",
                          field_goals_made=3, extra_points_made=2, offense_snaps=0))
db.add(NFLPlayerGameStats(player_id="rb2", game_id=800, team_abbr="KC",
                          rushing_yards=35.0, rushing_tds=0, receiving_tds=0,
                          offense_snaps=22))
db.commit()


# === 1. Registration and scoping ===========================================
print("--- registration ---")
check("RUSH_REC_YARDS is composite", is_composite_stat("RUSH_REC_YARDS"), True)
check("ANYTIME_TD is binary", is_binary_stat("ANYTIME_TD"), True)
check("a raw column is neither",
      is_composite_stat("RUSHING_YARDS") or is_binary_stat("RUSHING_YARDS"), False)

check("backs get rush+rec", "RUSH_REC_YARDS" in nfl_props_for_position("RB"), True)
check("QBs get pass+rush", "PASS_RUSH_YARDS" in nfl_props_for_position("QB"), True)
# A QB's combined RUSHING and RECEIVING yards is not a market anyone offers.
check("QBs do not get rush+rec", "RUSH_REC_YARDS" in nfl_props_for_position("QB"), False)
check("kickers get kicking points", "KICKING_POINTS" in nfl_props_for_position("K"), True)
# A kicker scoring a touchdown is a trick play once a decade.
check("kickers do not get anytime TD", "ANYTIME_TD" in nfl_props_for_position("K"), False)
check("kickers get no fantasy score",
      "FANTASY_HALF_PPR" in nfl_props_for_position("K"), False)


# === 2. The sum is of PROJECTIONS, not of raw totals ========================
print("--- composites add projections ---")
rush = project_nfl_player_stat(db, "rb1", 2, "rushing_yards", True)
rec = project_nfl_player_stat(db, "rb1", 2, "receiving_yards", True)
combo = project_nfl_composite_stat(db, "rb1", 2, "RUSH_REC_YARDS", True)

check("a composite projection is produced", combo is not None, True)
if combo and rush and rec:
    close("equals the sum of the component projections",
          combo["projected"], rush["projected"] + rec["projected"], 0.01)
    print(f"    rush {rush['projected']:.1f} + rec {rec['projected']:.1f} "
          f"= {combo['projected']:.1f}")

    # The sd must sit strictly between independence and perfect correlation.
    independent = math.sqrt(rush["sd"] ** 2 + rec["sd"] ** 2)
    perfectly = rush["sd"] + rec["sd"]
    print(f"    sd: independent {independent:.2f} < actual {combo['sd']:.2f} "
          f"< perfectly correlated {perfectly:.2f}")
    check("sd is wider than the independent case", combo["sd"] > independent, True)
    check("sd is tighter than simply adding them", combo["sd"] < perfectly, True)

    # And it must follow the stated constant, not some other arithmetic.
    r = NFL_COMPOSITE_CORRELATION
    expected = math.sqrt(rush["sd"] ** 2 + rec["sd"] ** 2
                         + 2 * r * rush["sd"] * rec["sd"])
    close("matches the declared correlation", combo["sd"], expected, 0.01)


# === 3. Weights are applied, not just summed ================================
print("--- weighted composites ---")
kick = project_nfl_composite_stat(db, "k1", 2, "KICKING_POINTS", True)
fgm = project_nfl_player_stat(db, "k1", 2, "field_goals_made", True)
xpm = project_nfl_player_stat(db, "k1", 2, "extra_points_made", True)
if kick and fgm and xpm:
    # 3 points a field goal, 1 an extra point.
    close("kicking points weights FGs at 3 and XPs at 1",
          kick["projected"], 3 * fgm["projected"] + 1 * xpm["projected"], 0.01)
    print(f"    {fgm['projected']:.1f} FG x3 + {xpm['projected']:.1f} XP x1 "
          f"= {kick['projected']:.1f}")

# A component the player never records must contribute nothing AND no
# variance - otherwise a back's fantasy score carries a phantom passing term.
fantasy = project_nfl_composite_stat(db, "rb1", 2, "FANTASY_HALF_PPR", True)
check("a fantasy score is produced", fantasy is not None, True)
if fantasy and rush and rec:
    # Rough floor: 0.1/yard on rushing + receiving alone.
    floor = 0.1 * (rush["projected"] + rec["projected"])
    check("fantasy score clears the yardage-only floor",
          fantasy["projected"] > floor, True)
    print(f"    half-PPR: {fantasy['projected']:.1f} (yardage alone {floor:.1f})")


# === 4. Anytime TD: a probability, not a line ===============================
print("--- anytime TD ---")
outcome = nfl_anytime_td_probability(db, "rb1", 2, True)
check("a probability is produced", outcome is not None, True)
if outcome:
    probability, expected = outcome
    # 1 - e^-lambda, the Poisson "at least one".
    close("follows 1 - exp(-lambda)", probability, 1 - math.exp(-expected), 0.001)
    check("a probability, not a rate", 0 < probability < 1, True)
    print(f"    expected {expected:.2f} TD -> {probability * 100:.0f}% to score")

# A player who never scores gets a floor, not a flat zero: the event is
# unlikely, not impossible, and 0% against a book price of +1200 is wrong in
# a way users notice.
never = nfl_anytime_td_probability(db, "rb2", 2, True)
if never:
    check("a non-scorer gets a floor rather than 0%", never[0] >= 0.01, True)
    check("but stays very low", never[0] < 0.20, True)

# The endpoint works with no line supplied - that is the anytime market.
response = get_nfl_player_projection(db, "rb1", 2, "ANYTIME_TD", is_home=True)
check("works with no line at all",
      isinstance(response, dict) and "error" in response, False)
if not (isinstance(response, dict) and "error" in response):
    check("a likelihood comes back anyway", response.likelihood is not None, True)
    check("percentage is in range", 0 <= response.likelihood.percentage <= 100, True)


# === 4b. The line SCALES ====================================================
print("--- over 1.5 TDs is a different question ---")
# "Anytime" is just this market at its lowest line. Treating it as yes/no
# would answer "did he score at all" for a bet placed on two or more.
check("poisson matches the closed form at 0.5",
      round(poisson_over(0.8, 0.5), 6), round(1 - math.exp(-0.8), 6))
check("and at 1.5",
      round(poisson_over(0.8, 1.5), 6),
      round(1 - math.exp(-0.8) * (1 + 0.8), 6))

# Higher lines must be strictly less likely - a monotonicity a bolted-on
# yes/no answer would violate by returning the same number for all of them.
probs = [poisson_over(1.1, ln) for ln in (0.5, 1.5, 2.5, 3.5)]
check("a higher line is strictly less likely",
      probs == sorted(probs, reverse=True) and len(set(probs)) == 4, True)
print("    lambda 1.1:  " + "   ".join(
    f"over {ln}: {p * 100:.0f}%" for ln, p in zip((0.5, 1.5, 2.5), probs)))

# Through the endpoint, which is what the UI calls.
anytime = get_nfl_player_projection(db, "rb1", 2, "ANYTIME_TD", is_home=True,
                                    line=0.5, direction="OVER")
two_plus = get_nfl_player_projection(db, "rb1", 2, "ANYTIME_TD", is_home=True,
                                     line=1.5, direction="OVER")
if not isinstance(anytime, dict) and not isinstance(two_plus, dict):
    check("over 1.5 is less likely than over 0.5",
          two_plus.likelihood.percentage < anytime.likelihood.percentage, True)
    print(f"    endpoint: over 0.5 = {anytime.likelihood.percentage}%, "
          f"over 1.5 = {two_plus.likelihood.percentage}%")

# UNDER is the complement, not a copy of the over. "Under 1.5 TDs" (at most
# one) is a real bet and used to come back as the over's number.
under = get_nfl_player_projection(db, "rb1", 2, "ANYTIME_TD", is_home=True,
                                  line=1.5, direction="UNDER")
if not isinstance(under, dict) and not isinstance(two_plus, dict):
    check("under is the complement of over",
          under.likelihood.percentage + two_plus.likelihood.percentage, 100)


# === 5. They can actually be SETTLED ========================================
print("--- settlement ---")


def make_bet(**kw):
    defaults = dict(user_id=1, sport=Sport.FOOTBALL, line=0,
                    direction=BetDirection.OVER, status=BetStatus.PENDING,
                    is_home=True, nfl_game_id=800, line_basis="MARGIN")
    bet = Bet(**{**defaults, **kw})
    db.add(bet)
    db.commit()
    db.refresh(bet)
    return bet


# Actuals in game 800: rb1 had 88 rushing + 42 receiving = 130.
v = resolve_bet(db, make_bet(prop_type="RUSH_REC_YARDS", line=120.5,
                             nfl_player_id="rb1"))
check("composite settles on the summed actual", (v.status, v.actual),
      (BetStatus.WON, 130.0))

v = resolve_bet(db, make_bet(prop_type="RUSH_REC_YARDS", line=140.5,
                             direction=BetDirection.OVER, nfl_player_id="rb1"))
check("and loses when it falls short", v.status, BetStatus.LOST)

# 3 FG x3 + 2 XP x1 = 11.
v = resolve_bet(db, make_bet(prop_type="KICKING_POINTS", line=9.5,
                             nfl_player_id="k1"))
check("kicking points settles with the weights", (v.status, v.actual),
      (BetStatus.WON, 11.0))

# rb1 scored exactly 1 TD in game 800. The line decides the outcome, which is
# the whole point of making this scale - settling it as a yes/no would pay an
# "over 1.5" bet on the strength of him scoring once.
v = resolve_bet(db, make_bet(prop_type="ANYTIME_TD", line=0.5,
                             nfl_player_id="rb1"))
check("over 0.5 wins when he scored once", (v.status, v.actual),
      (BetStatus.WON, 1.0))
v = resolve_bet(db, make_bet(prop_type="ANYTIME_TD", line=1.5,
                             nfl_player_id="rb1"))
check("over 1.5 LOSES on the same single touchdown", v.status, BetStatus.LOST)
v = resolve_bet(db, make_bet(prop_type="ANYTIME_TD", line=1.5,
                             direction=BetDirection.UNDER, nfl_player_id="rb1"))
check("under 1.5 wins on that same touchdown", v.status, BetStatus.WON)
v = resolve_bet(db, make_bet(prop_type="ANYTIME_TD", line=0.5,
                             nfl_player_id="rb2"))
check("a non-scorer loses the anytime line", v.status, BetStatus.LOST)

# A player absent from the box score is a VOID, not a loss.
v = resolve_bet(db, make_bet(prop_type="ANYTIME_TD", line=0.5, nfl_player_id="ghost"))
check("a player who didn't appear is VOID", v.status, BetStatus.VOID)


print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
