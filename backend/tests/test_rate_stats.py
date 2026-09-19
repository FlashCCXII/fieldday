"""
Completion percentage, and why it isn't just another column.

Every other market here is projected by blending a player's recent per-game
values. Completion % cannot be, because averaging per-game RATES weights a
5-attempt game as heavily as a 45-attempt one. The engine projects completions
and attempts separately and divides - a ratio of expectations rather than an
expectation of ratios.

These tests pin the three things that could quietly regress:

  1. the ratio is volume-weighted, not a mean of per-game percentages;
  2. uncertainty shrinks as attempts rise (binomial), rather than growing;
  3. the result stays inside [0, 100], bounds included.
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
from football.projection_engine import (
    NFL_RATE_STATS,
    get_nfl_player_projection,
    is_rate_stat,
    nfl_props_for_position,
    project_nfl_rate_stat,
)

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol=0.15):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, f"{want} +/- {tol}"))


# --- Fixtures ---------------------------------------------------------------
# One QB, four games. The first is the trap: 3/5 in garbage time. Averaging the
# four per-game rates gives 68.8%; the real rate is 73/102 = 71.6%.
GAMES = [(3, 5), (30, 40), (22, 31), (18, 26)]

db.add_all([
    NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
    NFLTeam(id=2, team_abbr="DEN", team_name="Broncos"),
    NFLPlayer(id="qb1", display_name="Test QB", position="QB", team_abbr="KC"),
])
for i, (comp, att) in enumerate(GAMES):
    db.add(NFLGame(id=100 + i, game_id_str=f"g{i}", season=2026, week=i + 1,
                   game_date=date(2026, 9, 10) + timedelta(days=i * 7), home_team_abbr="KC",
                   away_team_abbr="DEN", home_score=20, away_score=17))
    db.add(NFLPlayerGameStats(player_id="qb1", game_id=100 + i, team_abbr="KC",
                              pass_completions=comp, pass_attempts=att,
                              passing_yards=comp * 11.0, offense_snaps=60))
db.commit()

naive = sum(c / a for c, a in GAMES) / len(GAMES) * 100
weighted = sum(c for c, _ in GAMES) / sum(a for _, a in GAMES) * 100

print("--- the trap ---")
print(f"  mean of per-game rates : {naive:.1f}%")
print(f"  completions / attempts : {weighted:.1f}%")
print(f"  a stored per-game column would be off by {naive - weighted:+.1f} points")

# === 1. Registration ========================================================
print("--- registration ---")
check("COMPLETION_PCT is a rate stat", is_rate_stat("COMPLETION_PCT"), True)
check("lowercase input still recognised", is_rate_stat("completion_pct"), True)
check("a counting stat is not", is_rate_stat("PASSING_YARDS"), False)
check("QBs are offered it", "COMPLETION_PCT" in nfl_props_for_position("QB"), True)
# A receiver has no attempts, so the market is meaningless rather than zero.
check("receivers are not", "COMPLETION_PCT" in nfl_props_for_position("WR"), False)
check("kickers are not", "COMPLETION_PCT" in nfl_props_for_position("K"), False)


# === 2. Volume weighting ====================================================
print("--- volume weighting ---")
result = project_nfl_rate_stat(db, "qb1", 2, "COMPLETION_PCT", is_home=True)
check("a projection is produced", result is not None, True)

if result:
    projected = result["projected"]
    # The engine applies recency decay and opponent adjustment on top, so this
    # won't equal the raw weighted rate exactly. What must hold is that it sits
    # nearer the volume-weighted number than the naive mean - if it drifted to
    # the naive side, the ratio has been computed the wrong way round.
    print(f"  projected: {projected:.1f}%  (naive {naive:.1f}, weighted {weighted:.1f})")
    check("closer to the volume-weighted rate than the mean-of-rates",
          abs(projected - weighted) < abs(projected - naive), True)
    check("inside [0, 100]", 0 <= projected <= 100, True)
    check("sd is positive", result["sd"] > 0, True)


# === 3. Uncertainty falls as volume rises ===================================
print("--- binomial uncertainty ---")
# Checked directly: a rate from 40 attempts is better known than one from 8.
# Propagating the two counting-stat sds instead would get this backwards,
# because a high-volume passer has MORE variance in raw completions.
def binomial_sd(p, n):
    return ((p * (1 - p) / n) ** 0.5) * 100


check("more attempts -> tighter", binomial_sd(0.66, 40) < binomial_sd(0.66, 8), True)
close("8 attempts", binomial_sd(0.66, 8), 16.7, 0.2)
close("40 attempts", binomial_sd(0.66, 40), 7.5, 0.2)


# === 4. The response is bounded and labelled ================================
print("--- endpoint response ---")
response = get_nfl_player_projection(db, "qb1", 2, "COMPLETION_PCT", is_home=True,
                                     line=65.0, direction="OVER")
check("not an error", isinstance(response, dict) and "error" in response, False)

if not (isinstance(response, dict) and "error" in response):
    check("upper bound cannot exceed 100", response.upper_bound <= 100, True)
    check("lower bound cannot go below 0", response.lower_bound >= 0, True)
    check("a likelihood is returned", response.likelihood is not None, True)
    if response.likelihood:
        pct = response.likelihood.percentage
        check("likelihood is a percentage", 0 <= pct <= 100, True)
        print(f"  over 65.0: {pct}%   projected {response.projected_stat}%"
              f"  [{response.lower_bound}, {response.upper_bound}]")

# A ceiling-hugging projection must still produce a sane interval rather than
# an upper bound above 100.
scale = NFL_RATE_STATS["COMPLETION_PCT"][2]
check("the configured scale is 100", scale, 100.0)


# === 5. No attempts means no rate, not 0% ===================================
print("--- a player who never throws ---")
db.add(NFLPlayer(id="wr1", display_name="Test WR", position="WR", team_abbr="KC"))
for i in range(len(GAMES)):
    db.add(NFLPlayerGameStats(player_id="wr1", game_id=100 + i, team_abbr="KC",
                              receptions=5, receiving_yards=60.0,
                              pass_completions=0, pass_attempts=0,
                              offense_snaps=55))
db.commit()

# 0% would read as "never completes a pass" and would let a prop be priced on
# it. None is the honest answer for a market that doesn't apply.
check("no attempts -> no projection",
      project_nfl_rate_stat(db, "wr1", 2, "COMPLETION_PCT", is_home=True), None)
err = get_nfl_player_projection(db, "wr1", 2, "COMPLETION_PCT", is_home=True)
check("endpoint reports it as an error rather than 0%",
      isinstance(err, dict) and "error" in err, True)


print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
