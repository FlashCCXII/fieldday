"""
Matching bets to their game so they can settle themselves.

Background: bets tracked from the standalone Projections page carried no game
id, so the resolver - which needs a game to find a box score - skipped them
forever, and the screen told the user to set the result by hand. The bet
already knows the player or team, the opponent and when it was placed, which
identifies the game: the next meeting of those two sides.

Every case below is a way that match could go WRONG, because a wrong link
settles a bet against the wrong game, which is worse than leaving it pending:

  * a player TRADED since the bet - his current roster entry names the wrong
    side, but the box score of the game says who he played for;
  * a back-to-back - NBA teams meet on consecutive nights, so "the next
    meeting" depends on exactly when the bet was placed;
  * UTC vs US-local dates - a Thursday-night bet stored at 01:00 UTC Friday;
  * a meeting too far away to be the same bet;
  * NBA and NFL ids that collide (both leagues use small integers).

It also runs the whole loop end to end: an unlinked bet tracked through the API,
then settled by the same code the daily sweep runs.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from core import bet_linking as bl  # noqa: E402
from core.bet_resolution import apply_verdict, resolve_bet  # noqa: E402
from core.models import Bet, BetDirection, BetStatus, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

TODAY = date(2026, 10, 1)          # a fixed Thursday, so day-of-week rules are stable
db.add(User(id=1, email="u@example.com"))

# --- NFL fixture ---------------------------------------------------------------
# KC(1) and DEN(2) meet on day +3 (unplayed) and again on day +40 (too far).
# The traded player TRADED is on LV now, but played for KC in the finished game.
db.add_all([NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
            NFLTeam(id=2, team_abbr="DEN", team_name="Broncos"),
            NFLTeam(id=3, team_abbr="LV", team_name="Raiders")])
db.add_all([NFLPlayer(id="WR", display_name="Receiver", position="WR", team_abbr="KC"),
            NFLPlayer(id="TRADED", display_name="Traded", position="WR", team_abbr="LV"),
            NFLPlayer(id="NOTEAM", display_name="Nobody", position="WR", team_abbr=None)])
db.add_all([
    NFLGame(id=10, game_id_str="past", season=2026, week=3, game_date=TODAY - timedelta(days=5),
            home_team_abbr="DEN", away_team_abbr="KC", home_score=17, away_score=24),
    NFLGame(id=11, game_id_str="next", season=2026, week=4, game_date=TODAY + timedelta(days=3),
            home_team_abbr="KC", away_team_abbr="DEN"),
    NFLGame(id=12, game_id_str="far", season=2026, week=10, game_date=TODAY + timedelta(days=40),
            home_team_abbr="DEN", away_team_abbr="KC"),
])
db.add(NFLPlayerGameStats(player_id="TRADED", game_id=10, team_abbr="KC", receiving_yards=71.0))
db.add(NFLPlayerGameStats(player_id="WR", game_id=10, team_abbr="KC", receiving_yards=88.0))

# --- NBA fixture: a back-to-back, BOS(17) hosting LAL(12) on consecutive nights
# ids deliberately collide with NFL ones (12 vs team 12 etc.)
db.add_all([Team(id=12, full_name="Lakers", abbreviation="LAL"),
            Team(id=17, full_name="Celtics", abbreviation="BOS")])
db.add(Player(id=100, full_name="Star"))
db.add_all([
    Game(id=900, game_date=TODAY - timedelta(days=20), home_team_id=12, away_team_id=17,
         home_team_score=100, away_team_score=99),
    Game(id=901, game_date=TODAY, home_team_id=17, away_team_id=12,
         home_team_score=110, away_team_score=104),
    Game(id=902, game_date=TODAY + timedelta(days=1), home_team_id=17, away_team_id=12),
])
db.add(PlayerGameStats(player_id=100, game_id=900, team_id=12, is_home=True,
                       points=30, rebounds=8, assists=6, minutes_played=36))
db.add(PlayerGameStats(player_id=100, game_id=901, team_id=12, is_home=False,
                       points=28, rebounds=9, assists=11, minutes_played=35))
db.commit()


def nfl_bet(player="WR", opp=2, **kw):
    return Bet(user_id=1, sport=Sport.FOOTBALL, prop_type="RECEIVING_YARDS", line=60.5,
               direction=BetDirection.OVER, nfl_player_id=player, opponent_team_id=opp, **kw)


def nba_bet(**kw):
    return Bet(user_id=1, sport=Sport.BASKETBALL, prop_type="PTS", line=25.5,
               direction=BetDirection.OVER, basketball_player_id=100, opponent_team_id=17, **kw)


at = lambda d, h=18: datetime(d.year, d.month, d.day, h, 0)

# --- 1. At placement --------------------------------------------------------
print("1. placement-time linking")
b = nfl_bet()
check("links to the next UNPLAYED meeting",
      (bl.link_at_placement(db, b, at(TODAY)), b.nfl_game_id), ((True, "inferred"), 11))
check("...and says it was inferred", b.game_link_source, "inferred")

b = nfl_bet(nfl_game_id=10)
bl.link_at_placement(db, b, at(TODAY))
check("a game the client sent is kept, marked client", (b.nfl_game_id, b.game_link_source), (10, "client"))

b = nfl_bet(player="NOTEAM")
check("no team on record -> no link (never a guess)",
      (bl.link_at_placement(db, b, at(TODAY)), b.nfl_game_id), ((False, None), None))

b = nfl_bet(opp=3)
check("no meeting in the window -> no link", bl.link_at_placement(db, b, at(TODAY))[0], False)

b = nfl_bet()
bl.link_at_placement(db, b, at(TODAY + timedelta(days=5)))
check("a meeting beyond LOOKAHEAD_DAYS is not linked", b.nfl_game_id, None)

b = nba_bet()
bl.link_at_placement(db, b, at(TODAY, 20))
check("NBA back-to-back: placed on night 1 AFTER it's final -> night 2",
      b.basketball_game_id, 902)
check("NBA ids that collide with NFL ids resolve in the NBA tables", b.nfl_game_id, None)

# --- 2. After the fact ------------------------------------------------------
print("2. linking existing bets")
b = nfl_bet(player="TRADED", created_at=at(TODAY - timedelta(days=6)))
check("a TRADED player is matched by who he played for, not his current team",
      (bl.link_after_the_fact(db, b), b.nfl_game_id, b.game_link_source),
      (True, 10, "inferred_late"))

b = nba_bet(created_at=at(TODAY, 1))   # 01:00 UTC = the previous US evening
# The window opens the day before (no game that day), so the first meeting is
# night 1 - and never game 900, which was weeks earlier.
check("01:00 UTC opens the window a day early, and still finds the NEXT meeting",
      (bl.link_after_the_fact(db, b), b.basketball_game_id), (True, 901))
b = nba_bet(created_at=at(TODAY, 15))
bl.link_after_the_fact(db, b)
check("mid-afternoon UTC on game day -> that night's game, not yesterday's", b.basketball_game_id, 901)
b = nba_bet(created_at=at(TODAY + timedelta(days=1), 3))
bl.link_after_the_fact(db, b)
check("03:00 UTC after night 1 -> still night 1's calendar day is allowed",
      b.basketball_game_id, 901)
b = nba_bet(created_at=at(TODAY + timedelta(days=1), 14))
bl.link_after_the_fact(db, b)
check("14:00 UTC the day after night 1 -> night 2 (never last night's)",
      b.basketball_game_id, 902)

b = nfl_bet(nfl_game_id=12, created_at=at(TODAY))
check("already-linked bets are left alone",
      (bl.link_after_the_fact(db, b), b.nfl_game_id), (False, 12))

# --- 3. End to end: the sweep settles a bet that had no game -----------------
print("3. end to end")
legacy = nfl_bet(created_at=at(TODAY - timedelta(days=6)))   # before game 10, unlinked
db.add(legacy)
db.commit()
check("starts with no game", legacy.nfl_game_id, None)
check("the resolver alone can't settle it", resolve_bet(db, legacy).settled, False)
bl.link_after_the_fact(db, legacy)
verdict = resolve_bet(db, legacy)
apply_verdict(legacy, verdict)
db.commit()
check("linked, then settled from the box score (88 > 60.5)",
      (legacy.nfl_game_id, legacy.status, legacy.actual_value), (10, BetStatus.WON, 88.0))

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
