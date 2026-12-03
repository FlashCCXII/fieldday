"""core/experience.drop_returning: a player who missed his team's last 3 games isn't featured until he's played once."""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_returning.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402,F401  (registers every model)
from basketball.models import Game, Player, PlayerGameStats, Team  # noqa: E402
from core import experience, top_picks  # noqa: E402
from core.schemas import TopPick  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def cand(league, pid, name, game_id, game_date, is_home=True, team_abbr=None):
    pick = TopPick(league=league, game_id=game_id, game_date=game_date, player_id=pid, player_name=name, position="G",
                   team_abbr=team_abbr, is_home=is_home, opponent_team_id=2, prop="PTS", line=10.5, direction="OVER",
                   projected=12.0, recent_avg=10.0, gap_sds=0.5, probability=60, matchup="A @ B")
    return top_picks.Candidate(player_id=pid, game_id=game_id, score=0.5, probability=60, pick=pick)


Base.metadata.create_all(engine)
db = SessionLocal()
today = date.today()
# --- NBA: team 1 played on days -10, -8, -6, -4; the pick is for tonight ------------------------------
db.add_all([Team(id=1, full_name="Home", abbreviation="HOM"), Team(id=2, full_name="Away", abbreviation="AWY"),
            Team(id=3, full_name="Other", abbreviation="OTH")])
db.add_all([Player(id=i, full_name=n, team_id=1) for i, n in
            [(10, "Every Game"), (11, "Out Three"), (12, "Out Two"), (13, "Traded In"), (14, "Never Played")]])
for k, days in enumerate((10, 8, 6, 4)):
    gid = 100 + k
    db.add(Game(id=gid, game_date=today - timedelta(days=days), home_team_id=1, away_team_id=2,
                home_team_score=100, away_team_score=90))
    db.add(PlayerGameStats(player_id=10, game_id=gid, team_id=1, minutes_played=30))
    if days == 10:
        db.add(PlayerGameStats(player_id=11, game_id=gid, team_id=1, minutes_played=30))   # then missed 3
    if days >= 8:
        db.add(PlayerGameStats(player_id=12, game_id=gid, team_id=1, minutes_played=30))   # then missed 2
db.add(Game(id=200, game_date=today - timedelta(days=5), home_team_id=3, away_team_id=2, home_team_score=99,
            away_team_score=98))
db.add(PlayerGameStats(player_id=13, game_id=200, team_id=3, minutes_played=28))           # played for his old team
db.add(Game(id=300, game_date=today, home_team_id=1, away_team_id=2))                       # tonight
db.commit()
cs = [cand("nba", p, n, 300, today) for p, n in
      [(10, "Every Game"), (11, "Out Three"), (12, "Out Two"), (13, "Traded In"), (14, "Never Played")]]
kept = [c.pick.player_name for c in experience.drop_returning(db, "nba", cs)]
check("missed his team's last 3 games: not featured", "Out Three" in kept, False)
check("missed 2 of them: still featured", "Out Two" in kept, True)
check("played every game: featured", "Every Game" in kept, True)
check("traded in, played for his old team lately: featured", "Traded In" in kept, True)
check("no games at all: not featured", "Never Played" in kept, False)
db.add(PlayerGameStats(player_id=11, game_id=103, team_id=1, minutes_played=12))
db.commit()
check("back in after one game", "Out Three" in [c.pick.player_name for c in experience.drop_returning(db, "nba", cs)],
      True)
db.add(Game(id=301, game_date=today, home_team_id=3, away_team_id=2))
db.commit()
newbie = [cand("nba", 14, "Never Played", 301, today)]
db.query(Game).filter(Game.id == 200).delete()
db.commit()
check("a team with too few games to tell: kept", len(experience.drop_returning(db, "nba", newbie)), 1)

# --- the generic engine (NHL) -------------------------------------------------------------------------
db.add_all([LeagueTeam(id=1, league="nhl", ext_id="1", name="Aaa", abbr="AAA"),
            LeagueTeam(id=2, league="nhl", ext_id="2", name="Bbb", abbr="BBB"),
            LeaguePlayer(id=50, league="nhl", ext_id="50", name="Skater Back", team_id=1),
            LeaguePlayer(id=51, league="nhl", ext_id="51", name="Skater Regular", team_id=1)])
for k, days in enumerate((9, 7, 5, 3)):
    gid = 500 + k
    db.add(LeagueGame(id=gid, league="nhl", ext_id=f"g{k}", season=2026, game_date=today - timedelta(days=days),
                      home_team_id=2, away_team_id=1, home_score=3, away_score=2))
    db.add(LeaguePlayerGameStat(league="nhl", game_id=gid, player_id=51, team_id=1, usage=18, stats={"sog": 3}))
    if days == 9:
        db.add(LeaguePlayerGameStat(league="nhl", game_id=gid, player_id=50, team_id=1, usage=18, stats={"sog": 3}))
db.add(LeagueGame(id=600, league="nhl", ext_id="tonight", season=2026, game_date=today, home_team_id=2, away_team_id=1))
db.commit()
hk = [cand("nhl", 50, "Skater Back", 600, today, is_home=False), cand("nhl", 51, "Skater Regular", 600, today, is_home=False)]
check("NHL: the away side's games are his team's",
      [c.pick.player_name for c in experience.drop_returning(db, "nhl", hk)], ["Skater Regular"])
check("an unknown sport drops nothing", len(experience.drop_returning(db, "cricket", hk)), 2)

# --- Hot & Cold: a streak from before an absence isn't shown -------------------------------------------
def line(league, pid, game_id, is_home=True):
    return {"league": league, "player_id": pid, "game_id": game_id, "is_home": is_home, "team_abbr": None}

nba = [line("nba", "10", 300), line("nba", "14", 300), line("nba", "12", None)]
check("NBA Hot & Cold: no games for his team lately -> gone, a regular stays, a line with no game stays",
      [t["player_id"] for t in experience.drop_returning_trends(db, "nba", nba)], ["10", "12"])
nhl = [line("nhl", 50, 600, is_home=False), line("nhl", 51, 600, is_home=False)]
check("NHL Hot & Cold: the absent skater's streak is dropped",
      [t["player_id"] for t in experience.drop_returning_trends(db, "nhl", nhl)], [51])
check("Hot & Cold, an unknown sport: nothing dropped", len(experience.drop_returning_trends(db, "cricket", nhl)), 2)
check("Hot & Cold, nothing to check", experience.drop_returning_trends(db, "nba", []), [])
db.close()

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
