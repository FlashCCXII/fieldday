"""
Injured starters on the matchup roster (Oct 2026: Baker Mayfield ruled out and
still listed as the Buccaneers' QB1).

Out / Doubtful for this game's week drops a player below every healthy player
in his group, so the backup becomes QB1; last week's Out carries forward until
this week's report clears him.
"""
import os
import sys
import types
from datetime import date, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import main as api  # noqa: E402
from database.base import Base  # noqa: E402
from football.models import NFLGame, NFLInjury, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


TODAY = date.today()
db.add_all([
    NFLTeam(id=1, team_abbr="TB", team_name="Buccaneers"), NFLTeam(id=2, team_abbr="DET", team_name="Lions"),
    NFLPlayer(id="baker", display_name="Baker Mayfield", position="QB", team_abbr="TB"),
    NFLPlayer(id="backup", display_name="Backup QB", position="QB", team_abbr="TB"),
    NFLPlayer(id="wr1", display_name="Top Receiver", position="WR", team_abbr="TB"),
])
for i in range(5):
    gid = 100 + i
    db.add(NFLGame(id=gid, game_id_str=f"g{i}", season=2026, week=i + 1, game_date=TODAY - timedelta(days=(5 - i) * 7),
                   home_team_abbr="TB", away_team_abbr="DET", home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="baker", game_id=gid, team_abbr="TB", pass_attempts=34, offense_snaps=64))
    db.add(NFLPlayerGameStats(player_id="wr1", game_id=gid, team_abbr="TB", targets=8, offense_snaps=55))
    if i == 4:
        db.add(NFLPlayerGameStats(player_id="backup", game_id=gid, team_abbr="TB", pass_attempts=3, offense_snaps=4))
db.add(NFLGame(id=200, game_id_str="up", season=2026, week=6, game_date=TODAY + timedelta(days=3),
               home_team_abbr="TB", away_team_abbr="DET"))
db.commit()


def qbs():
    r = api.get_matchup_roster(game_id=200, league="nfl", db=db)
    q = sorted((p for p in r.home_players if p.position == "QB"), key=lambda p: p.depth_rank)
    return [(p.name, p.depth_rank, p.injury_status, p.is_primary) for p in q]


def report(week, status=None, practice=None):
    db.query(NFLInjury).delete()
    if week is not None:
        db.add(NFLInjury(player_id="baker", season=2026, week=week, team_abbr="TB", position="QB",
                         report_status=status, practice_status=practice))
    db.commit()


report(None)
check("healthy: the starter is QB1", qbs()[0][:2], ("Baker Mayfield", 1))

report(6, "Out")
check("Out this week: the backup is QB1 and shown",
      qbs(), [("Backup QB", 1, None, True), ("Baker Mayfield", 2, "Out", True)])

report(6, "Doubtful")
check("Doubtful: same", qbs()[0][:2], ("Backup QB", 1))

report(6, "Questionable")
check("Questionable: still the starter, tagged", qbs()[0][:3], ("Baker Mayfield", 1, "Questionable"))

report(5, "Out")
check("Out last week, nothing yet this week: carried forward",
      qbs()[1][:3], ("Baker Mayfield", 2, "Out last week"))


def two(rows):
    db.query(NFLInjury).delete()
    db.add_all([NFLInjury(player_id="baker", season=2026, team_abbr="TB", position="QB", **r) for r in rows])
    db.commit()


two([dict(week=5, report_status="Out"), dict(week=6, practice_status="Full Participation in Practice")])
check("...until a full practice this week clears him", qbs()[0][:3], ("Baker Mayfield", 1, None))
two([dict(week=5, report_status="Out"), dict(week=6, practice_status="Did Not Participate In Practice")])
check("not practising: still carried", qbs()[0][:2], ("Backup QB", 1))

wr = [p for p in api.get_matchup_roster(game_id=200, league="nfl", db=db).home_players if p.position == "WR"][0]
check("other groups untouched", (wr.depth_rank, wr.injury_status), (1, None))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
