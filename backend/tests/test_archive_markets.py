"""What the projection archive tracks for the generic leagues (history/archive.py), and how it settles CFB."""
import os
import sys
import types
from datetime import date

DB = "/tmp/fieldday_archive_markets.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines import props  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402
from history import archive  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# Every Top Picks market has a track record, in every league that picks it.
missing = []
for lg, groups in props.PRIMARY.items():
    for g in groups:
        for m in main.GAMELINES_PICK_MARKETS.get(g, []):
            if m not in archive.LEAGUE_MARKETS.get(lg, {}).get(g, []):
                missing.append((lg, g, m))
check("every Top Picks market is archived", missing, [])
check("CFB passers: attempts and TDs tracked",
      {"PASS_ATTEMPTS", "PASSING_TDS"} <= set(archive.LEAGUE_MARKETS["cfb"]["passer"]), True)
check("CFB rushers: rush + rec yards tracked", "RUSH_REC_YARDS" in archive.LEAGUE_MARKETS["cfb"]["rusher"], True)
for lg in ("epl", "ucl"):
    for g in ("midfielder", "defender"):
        check(f"{lg} {g}s: passes and tackles tracked",
              {"PASSES", "TACKLES"} <= set(archive.LEAGUE_MARKETS[lg][g]), True)
every_market = {m for lg, groups in archive.LEAGUE_MARKETS.items() if lg not in ("nba",)
                for ms in groups.values() for m in ms
                if lg in props.MARKETS and props.market(lg, m) is None}
check("every archived market exists in the engine", every_market, set())

# Settling CFB: a receiver with a row but no receiving category caught 0, as the projection counts it.
Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([LeagueTeam(id=1, league="cfb", ext_id="1", name="Aaa", abbr="AAA"),
            LeagueTeam(id=2, league="cfb", ext_id="2", name="Bbb", abbr="BBB"),
            LeagueTeam(id=3, league="mlb", ext_id="3", name="Ccc", abbr="CCC"),
            LeagueTeam(id=4, league="mlb", ext_id="4", name="Ddd", abbr="DDD")])
db.add_all([LeaguePlayer(id=10, league="cfb", ext_id="10", name="Wideout", position="WR", team_id=1),
            LeaguePlayer(id=11, league="cfb", ext_id="11", name="Passer", position="QB", team_id=1),
            LeaguePlayer(id=20, league="mlb", ext_id="20", name="Arm", position="P", team_id=3)])
db.add(LeagueGame(id=1, league="cfb", ext_id="g1", season=2026, game_date=date(2026, 11, 28), home_team_id=1,
                  away_team_id=2, home_score=24, away_score=17, completed=True))
db.add(LeagueGame(id=2, league="mlb", ext_id="g2", season=2026, game_date=date(2026, 9, 1), home_team_id=3,
                  away_team_id=4, home_score=3, away_score=2, completed=True))
db.add_all([LeaguePlayerGameStat(league="cfb", game_id=1, player_id=10, team_id=1, usage=1, stats={"rushAtt": 1, "rushYds": 4}),
            LeaguePlayerGameStat(league="cfb", game_id=1, player_id=11, team_id=1, usage=30,
                                 stats={"passAtt": 28, "passCmp": 19, "passYds": 231, "passTD": 0}),
            LeaguePlayerGameStat(league="mlb", game_id=2, player_id=20, team_id=3, usage=24,
                                 stats={"p_strikeouts": 7, "p_outs": 18, "p_battersFaced": 24})])
db.commit()
final, lines = archive._final_and_lines(db, "cfb", 1)
check("CFB: a 0-catch game settles as 0 receptions", (final, lines["10"][1]("RECEPTIONS")), (True, 0.0))
check("CFB: the newly tracked markets settle", (lines["11"][1]("PASS_ATTEMPTS"), lines["11"][1]("PASSING_TDS"),
                                                lines["10"][1]("RUSH_REC_YARDS")), (28.0, 0.0, 4.0))
_, mlb = archive._final_and_lines(db, "mlb", 2)
check("MLB keeps None for a phase he didn't play (no zero-fill outside CFB)", mlb["20"][1]("HITS"), None)
db.close()

# Two parallel snapshot jobs: every archived league in exactly one, and the workflow runs both.
jobs = [lg for group in archive.SNAPSHOT_JOBS.values() for lg in group]
check("every archived league is in exactly one snapshot job", sorted(jobs), sorted(archive.ARCHIVE_LEAGUES))
wf = open(os.path.join(os.path.dirname(__file__), "..", "..", ".github", "workflows", "projection-snapshots.yml")).read()
check("the workflow runs each job", [f"--job {j}" in wf for j in archive.SNAPSHOT_JOBS], [True] * len(archive.SNAPSHOT_JOBS))
calls = []
real = archive.fill_actuals, archive.snapshot_upcoming
import database.schema_migrations as _sm  # noqa: E402
_sm.run_migrations = lambda engine: None          # Postgres-only statements; nothing to migrate here
archive.fill_actuals = lambda db: calls.append("fill")
archive.snapshot_upcoming = lambda db, days, run, league: calls.append(league)
archive.main(["snapshot", "--job", "cfb-soccer", "--skip-fill"])
check("the CFB/soccer job snapshots only its leagues and doesn't settle", calls,
      [lg for lg in archive.SNAPSHOT_JOBS["cfb-soccer"] if __import__("core.leagues").leagues.is_live(lg)])
calls.clear()
archive.main(["snapshot", "--job", "core"])
check("the core job settles first", calls[:1], ["fill"])
archive.fill_actuals, archive.snapshot_upcoming = real

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
