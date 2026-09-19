"""
Regression tests for the bet-tracking fixes.

Runs against in-memory SQLite - the point is the Python-level logic (which
table an id is resolved against, how a verdict is reached), not Postgres
specifics. Removing the FKs from `bets` is what makes SQLite viable here.
"""
import os
import sys
from datetime import date

os.environ.setdefault("DATABASE_URL", "sqlite://")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
from basketball.models import Game, Player, PlayerGameStats, Team, TeamGameStats
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam
from core.models import Bet, BetDirection, BetStatus, Sport, User
from core.bet_resolution import apply_verdict, resolve_bet
from core import sport_registry

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- Fixtures: deliberately COLLIDING ids across the two leagues -------------
db.add_all([
    Team(id=12, full_name="Los Angeles Lakers", abbreviation="LAL"),
    Team(id=17, full_name="Boston Celtics", abbreviation="BOS"),
    NFLTeam(id=12, team_abbr="HOU", team_name="Texans"),
    NFLTeam(id=17, team_abbr="KC", team_name="Chiefs"),
    Player(id=100, full_name="LeBron James"),
    NFLPlayer(id="00-0034796", display_name="Lamar Jackson", position="QB", team_abbr="KC"),
    User(id=1, email="t@example.com"),
])
# Same id (900) in both leagues' game tables, again on purpose.
db.add_all([
    Game(id=900, game_date=date(2026, 3, 1), home_team_id=17, away_team_id=12,
         home_team_score=110, away_team_score=104),
    Game(id=901, game_date=date(2026, 3, 8), home_team_id=17, away_team_id=12),  # not played
    NFLGame(id=900, game_id_str="2025_05_KC_HOU", season=2025, week=5,
            game_date=date(2025, 10, 5), home_team_abbr="HOU", away_team_abbr="KC",
            home_score=20, away_score=27),
])
db.add_all([
    PlayerGameStats(player_id=100, game_id=900, team_id=12, is_home=False,
                    points=28, rebounds=9, assists=11, minutes_played=36.0),
    TeamGameStats(team_id=12, game_id=900, is_home=False, points=104, rebounds=41),
    NFLPlayerGameStats(player_id="00-0034796", game_id=900, team_abbr="KC",
                       passing_yards=262.0, passing_tds=2, interceptions=1.0,
                       rushing_yards=54.0, offense_snaps=64),
])
db.commit()


def make_bet(**kw):
    defaults = dict(user_id=1, line=0, direction=BetDirection.OVER,
                    status=BetStatus.PENDING, is_home=False)
    bet = Bet(**{**defaults, **kw})
    db.add(bet)
    db.commit()
    db.refresh(bet)
    return bet


# === 1. Sport-aware name resolution (the reported bug) ======================
print("--- 1. Wrong-sport team mapping ---")

nfl_bet = make_bet(sport=Sport.FOOTBALL, prop_type="PASSING_YARDS", line=249.5,
                   nfl_player_id="00-0034796", nfl_team_id=17,
                   opponent_team_id=12, nfl_game_id=900)
nba_bet = make_bet(sport=Sport.BASKETBALL, prop_type="PTS", line=26.5,
                   basketball_player_id=100, basketball_team_id=12,
                   opponent_team_id=17, basketball_game_id=900)

check("NFL bet opponent (id 12) -> NFL table",
      sport_registry.team_name(db, Sport.FOOTBALL, 12), "Texans")
check("NBA bet opponent (id 17) -> NBA table",
      sport_registry.team_name(db, Sport.BASKETBALL, 17), "Boston Celtics")
check("NFL bet subject team",
      sport_registry.team_name(db, Sport.FOOTBALL, nfl_bet.nfl_team_id), "Chiefs")
check("NBA bet subject team",
      sport_registry.team_name(db, Sport.BASKETBALL, nba_bet.basketball_team_id),
      "Los Angeles Lakers")
check("NFL player name", sport_registry.player_name(db, Sport.FOOTBALL, "00-0034796"),
      "Lamar Jackson")
check("NBA player name", sport_registry.player_name(db, Sport.BASKETBALL, 100),
      "LeBron James")

# The old code's behaviour, reproduced, to show the ids really do collide.
legacy = db.query(Team).filter(Team.id == 12).first()
print(f"  (old sport-blind lookup for NFL opponent id 12 returned: {legacy.full_name!r})")


# === 2. Resolution ==========================================================
print("--- 2. Auto-resolution ---")

cases = [
    # (description, bet kwargs, expected status, expected actual)
    ("NFL passing yards 262 > 249.5 OVER -> WON",
     dict(sport=Sport.FOOTBALL, prop_type="PASSING_YARDS", line=249.5,
          direction=BetDirection.OVER, nfl_player_id="00-0034796", nfl_game_id=900),
     BetStatus.WON, 262.0),
    ("NFL passing yards 262 > 249.5 UNDER -> LOST",
     dict(sport=Sport.FOOTBALL, prop_type="PASSING_YARDS", line=249.5,
          direction=BetDirection.UNDER, nfl_player_id="00-0034796", nfl_game_id=900),
     BetStatus.LOST, 262.0),
    ("NFL interceptions exactly 1.0 vs line 1 -> PUSH",
     dict(sport=Sport.FOOTBALL, prop_type="INTERCEPTIONS", line=1,
          direction=BetDirection.OVER, nfl_player_id="00-0034796", nfl_game_id=900),
     BetStatus.PUSH, 1.0),
    ("NBA points 28 > 26.5 OVER -> WON",
     dict(sport=Sport.BASKETBALL, prop_type="PTS", line=26.5,
          direction=BetDirection.OVER, basketball_player_id=100, basketball_game_id=900),
     BetStatus.WON, 28.0),
    ("NBA assists 11 < 12.5 UNDER -> WON",
     dict(sport=Sport.BASKETBALL, prop_type="AST", line=12.5,
          direction=BetDirection.UNDER, basketball_player_id=100, basketball_game_id=900),
     BetStatus.WON, 11.0),
    ("NBA team points 104 vs 99.5 OVER -> WON",
     dict(sport=Sport.BASKETBALL, prop_type="TEAM_POINTS", line=99.5,
          direction=BetDirection.OVER, basketball_team_id=12, basketball_game_id=900),
     BetStatus.WON, 104.0),
    ("NBA combined score 214 vs 220.5 UNDER -> WON",
     dict(sport=Sport.BASKETBALL, prop_type="COMBINED_SCORE", line=220.5,
          direction=BetDirection.UNDER, basketball_team_id=12, basketball_game_id=900),
     BetStatus.WON, 214.0),
    ("NBA moneyline, away team lost -> LOST",
     dict(sport=Sport.BASKETBALL, prop_type="MONEYLINE", line=0,
          direction=BetDirection.OVER, basketball_team_id=12, basketball_game_id=900),
     BetStatus.LOST, 104.0),
    ("NFL moneyline, away team won -> WON",
     dict(sport=Sport.FOOTBALL, prop_type="MONEYLINE", line=0,
          direction=BetDirection.OVER, nfl_team_id=17, nfl_game_id=900),
     BetStatus.WON, 27.0),
    ("Player with no box-score line -> VOID (did not play)",
     dict(sport=Sport.BASKETBALL, prop_type="PTS", line=10,
          direction=BetDirection.OVER, basketball_player_id=999, basketball_game_id=900),
     BetStatus.VOID, None),
]

for desc, kw, want_status, want_actual in cases:
    bet = make_bet(**kw)
    v = resolve_bet(db, bet)
    check(desc, (v.status, v.actual), (want_status, want_actual))

# Cases that must NOT settle.
unsettled = [
    ("Game not yet played stays PENDING",
     dict(sport=Sport.BASKETBALL, prop_type="PTS", line=26.5,
          basketball_player_id=100, basketball_game_id=901)),
    ("Bet with no linked game stays PENDING",
     dict(sport=Sport.BASKETBALL, prop_type="PTS", line=26.5, basketball_player_id=100)),
    # A spread with no recorded basis predates the two sports agreeing on a
    # sign, so -3.5 might mean "favoured by 3.5" or "underdog by 3.5". Nothing
    # in the row distinguishes them, and a guess would settle real bets at
    # random - so these stay pending and get flagged for manual confirmation.
    ("SPREAD with no recorded basis is refused",
     dict(sport=Sport.FOOTBALL, prop_type="SPREAD", line=-3.5,
          nfl_team_id=17, nfl_game_id=900)),
    ("SPREAD in a basis we no longer use is refused",
     dict(sport=Sport.FOOTBALL, prop_type="SPREAD", line=-3.5, line_basis="BOOK",
          nfl_team_id=17, nfl_game_id=900)),
]
for desc, kw in unsettled:
    bet = make_bet(**kw)
    v = resolve_bet(db, bet)
    check(desc, v.settled, False)
    print(f"    reason: {v.reason}")


# === 2b. Spreads recorded as a margin ======================================
print("--- 2b. SPREAD as a margin ---")
# Fixtures: NFL 900 is KC (id 17) 27 at HOU (id 12) 20, so KC's margin is +7
# and HOU's is -7. NBA 900 is LAL (id 12) 104 at BOS (id 17) 110: BOS +6.
#
# The point of the margin convention is that none of this needs a special
# case - a spread compares to its line exactly like passing yards do.
spreads = [
    ("won by more than the line -> OVER wins",
     dict(sport=Sport.FOOTBALL, line=3.5, direction=BetDirection.OVER,
          nfl_team_id=17, nfl_game_id=900), BetStatus.WON, 7.0),
    ("won by more than the line -> UNDER loses",
     dict(sport=Sport.FOOTBALL, line=3.5, direction=BetDirection.UNDER,
          nfl_team_id=17, nfl_game_id=900), BetStatus.LOST, 7.0),
    ("didn't cover -> OVER loses",
     dict(sport=Sport.FOOTBALL, line=9.5, direction=BetDirection.OVER,
          nfl_team_id=17, nfl_game_id=900), BetStatus.LOST, 7.0),
    # The losing side's margin is negative, which is the whole reason the sign
    # has to be pinned down. An underdog bet is an ordinary UNDER on a
    # negative number.
    ("the beaten team's margin is negative",
     dict(sport=Sport.FOOTBALL, line=-3.5, direction=BetDirection.UNDER,
          nfl_team_id=12, nfl_game_id=900), BetStatus.WON, -7.0),
    ("losing by less than the line -> OVER wins",
     dict(sport=Sport.FOOTBALL, line=-10.5, direction=BetDirection.OVER,
          nfl_team_id=12, nfl_game_id=900), BetStatus.WON, -7.0),
    # Whole-number lines are exactly where a push happens, and a margin is
    # always a whole number - so this is commoner here than on any other market.
    ("margin landing exactly on the line is a PUSH",
     dict(sport=Sport.FOOTBALL, line=7, direction=BetDirection.OVER,
          nfl_team_id=17, nfl_game_id=900), BetStatus.PUSH, 7.0),
    ("NBA settles by the same rule",
     dict(sport=Sport.BASKETBALL, line=4.5, direction=BetDirection.OVER,
          basketball_team_id=17, basketball_game_id=900), BetStatus.WON, 6.0),
    ("NBA underdog",
     dict(sport=Sport.BASKETBALL, line=-4.5, direction=BetDirection.UNDER,
          basketball_team_id=12, basketball_game_id=900), BetStatus.WON, -6.0),
]
for desc, kw, want_status, want_actual in spreads:
    bet = make_bet(prop_type="SPREAD", line_basis="MARGIN", **kw)
    v = resolve_bet(db, bet)
    check(f"SPREAD: {desc}", (v.status, v.actual), (want_status, want_actual))

# A spread attached to a game its team isn't playing in must not settle
# against whichever side happens to be listed first.
stray = make_bet(sport=Sport.FOOTBALL, prop_type="SPREAD", line=1.5,
                 line_basis="MARGIN", nfl_team_id=99, nfl_game_id=900)
check("SPREAD: team not in the game stays pending", resolve_bet(db, stray).settled, False)

# The flag the UI reads must agree with what the resolver actually does.
from core.bet_resolution import auto_resolvable  # noqa: E402

legacy = make_bet(sport=Sport.FOOTBALL, prop_type="SPREAD", line=-3.5,
                  nfl_team_id=17, nfl_game_id=900)
current = make_bet(sport=Sport.FOOTBALL, prop_type="SPREAD", line=-3.5,
                   line_basis="MARGIN", nfl_team_id=17, nfl_game_id=900)
check("auto_resolvable false for a legacy spread",
      auto_resolvable(legacy, has_game=True), False)
check("auto_resolvable true for a margin spread",
      auto_resolvable(current, has_game=True), True)
check("auto_resolvable false without a game",
      auto_resolvable(current, has_game=False), False)
# Every market that the resolver refuses must be reported as needing a manual
# result, or it sits pending with nothing asking anyone to look at it.
for bet in (legacy, current, stray):
    settles = resolve_bet(db, bet).settled
    flagged = auto_resolvable(bet, has_game=True)
    if settles and not flagged:
        check(f"flag disagrees with resolver for bet {bet.id}", True, False)

# apply_verdict must be a no-op for an unsettled verdict, and must write for a
# settled one.
b = make_bet(sport=Sport.FOOTBALL, prop_type="RUSHING_YARDS", line=40.5,
             direction=BetDirection.OVER, nfl_player_id="00-0034796", nfl_game_id=900)
check("apply_verdict writes", apply_verdict(b, resolve_bet(db, b)), True)
db.commit(); db.refresh(b)
check("status persisted", b.status, BetStatus.WON)
check("actual persisted", b.actual_value, 54.0)
check("settled_by recorded", b.settled_by, "auto")
check("re-resolving a settled bet is a no-op", resolve_bet(db, b).settled, False)


# === 3. Deterministic NFL game ids ==========================================
print("--- 3. Stable NFL ids ---")
import types
import pandas as pd

# data_seeder imports nfl_data_py at module scope purely to fetch data; the id
# function under test is pure pandas, so a stub is enough to import it.
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
from database.data_seeder import deterministic_game_ids

frame = pd.DataFrame({
    "season": [2025, 2025, 2024],
    "week": [5, 5, 18],
    "away_team_abbr": ["KC", "BUF", "KC"],
    "home_team_abbr": ["HOU", "MIA", "DEN"],
})
first = deterministic_game_ids(frame).tolist()
# Same games, different arrival order and a different starting table size.
shuffled = frame.iloc[[2, 0, 1]].reset_index(drop=True)
second = deterministic_game_ids(shuffled).tolist()

check("ids are order-independent", [second[1], second[2], second[0]], first)
check("ids are unique", len(set(first)), 3)
check("ids fit in a 32-bit int", max(first) < 2_147_483_647, True)
print(f"    sample ids: {first}")

try:
    deterministic_game_ids(pd.DataFrame({
        "season": [2025], "week": [1], "away_team_abbr": ["XYZ"], "home_team_abbr": ["KC"],
    }))
    check("unknown abbreviation raises", False, True)
except KeyError:
    check("unknown abbreviation raises", True, True)


# === 4. Season inference and fixtures-without-stats ==========================
print("--- 4. Season rollover ---")
from database.seasons import LAST_LEGACY_WEEKLY_SEASON, current_nba_season, current_nfl_season

check("Sept belongs to that year's NFL season", current_nfl_season(date(2026, 9, 13)), 2026)
check("Jan belongs to the previous NFL season", current_nfl_season(date(2027, 1, 20)), 2026)
check("Feb (Super Bowl) still the previous season", current_nfl_season(date(2027, 2, 8)), 2026)
check("March rolls the NFL season over", current_nfl_season(date(2027, 3, 1)), 2027)
check("NBA labelled by end year, rolls in July", current_nba_season(date(2026, 7, 1)), 2027)
check("NBA before July stays on the finishing season", current_nba_season(date(2026, 6, 1)), 2026)

# A schedule with no box scores must still load its fixtures. This is the state
# between the schedule release and week 1 - and the state that left the app
# showing only last season's Super Bowl.
print("--- 5. Fixtures load without stats ---")
import database.data_seeder as seeder

seeder.engine = engine  # write into this test's SQLite, not a real database
schedule = pd.DataFrame({
    "game_id": ["2026_01_KC_HOU", "2026_01_BUF_MIA"],
    "season": [2026, 2026],
    "week": [1, 1],
    "gameday": ["2026-09-10", "2026-09-13"],
    "home_team": ["HOU", "MIA"],
    "away_team": ["KC", "BUF"],
    "home_score": [None, None],
    "away_score": [None, None],
})
seeder.process_and_load_data(pd.DataFrame(), schedule, pd.DataFrame(), None)

loaded = db.query(NFLGame).filter(NFLGame.season == 2026).all()
check("both fixtures written", len(loaded), 2)
check("scores left null (marks 'not played')",
      all(g.home_score is None for g in loaded), True)
check("fixture ids are the derived ones",
      sorted(g.id for g in loaded), sorted(deterministic_game_ids(pd.DataFrame({
          "season": [2026, 2026], "week": [1, 1],
          "away_team_abbr": ["KC", "BUF"], "home_team_abbr": ["HOU", "MIA"],
      })).tolist()))

# An empty schedule is the only case that should load nothing.
before = db.query(NFLGame).count()
seeder.process_and_load_data(pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), None)
check("empty schedule loads nothing", db.query(NFLGame).count(), before)


# === Report =================================================================
print(f"\n{'='*60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
