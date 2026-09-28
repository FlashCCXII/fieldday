"""
Dates and kickoffs in US Eastern, and games that stay listed until they finish.

Reported 27 Sept 2026: Sunday Night Football vanished before kickoff, and most
games disappeared around their start. The server's date.today() is UTC, and
UTC midnight is 8pm ET - the whole evening slate dropped off at 8pm. Also:
CFB kickoffs showed the UTC hour as if Eastern, and Saturday night games were
dated Sunday.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_clock.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from core import clock  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- clock -------------------------------------------------------------------------
sun_night = datetime(2026, 9, 28, 0, 30, tzinfo=timezone.utc)      # 8:30pm ET Sunday
check("8:30pm ET Sunday is still Sunday", clock.sports_today(sun_night), date(2026, 9, 27))
check("naive datetimes are read as UTC", clock.sports_today(datetime(2026, 9, 28, 0, 30)), date(2026, 9, 27))
check("SNF 20:20 ET -> 00:20 UTC next day",
      clock.iso_utc(clock.start_utc(date(2026, 9, 27), "20:20")), "2026-09-28T00:20:00Z")
check("winter: 13:00 EST -> 18:00 UTC",
      clock.iso_utc(clock.start_utc(date(2026, 12, 6), "13:00")), "2026-12-06T18:00:00Z")
check("no kickoff -> no instant", clock.start_utc(date(2026, 9, 27), None), None)
check("has_started", (clock.has_started("2026-09-28T00:20:00Z", sun_night),
                      clock.has_started("2026-09-28T01:00:00Z", sun_night),
                      clock.has_started(None, sun_night)), (True, False, False))

# --- CFB parsing -------------------------------------------------------------------
from gamelines import cfb_source as src  # noqa: E402

base = {"id": 1, "homeId": 1, "awayId": 2, "season": 2026, "week": 5}
p = src.parse_game({**base, "startDate": "2026-09-27T00:00:00.000Z"})       # 8pm ET Saturday
check("CFB Saturday 8pm ET is dated Saturday", p["game_date"], date(2026, 9, 26))
p = src.parse_game({**base, "startDate": "2026-10-03T04:00:00.000Z", "startTimeTBD": True})
check("TBD kickoff keeps the date, drops the placeholder time",
      (p["game_date"], p["start_time"]), (date(2026, 10, 3), None))

# --- schedule endpoints --------------------------------------------------------------
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLTeam  # noqa: E402
from gamelines.models import LeagueGame, LeagueTeam  # noqa: E402

Base.metadata.create_all(engine)
db = SessionLocal()
SUN = date(2026, 9, 27)
db.add_all([NFLTeam(id=i, team_abbr=a, team_name=a) for i, a in enumerate(["KC", "BUF", "DAL", "NYG", "SF", "LAR"], 1)])
db.add_all([
    NFLGame(id=1, game_id_str="early", season=2026, week=4, game_date=SUN, kickoff_time="13:00",
            home_team_abbr="KC", away_team_abbr="BUF", home_score=27, away_score=24),
    NFLGame(id=2, game_id_str="snf", season=2026, week=4, game_date=SUN, kickoff_time="20:20",
            home_team_abbr="DAL", away_team_abbr="NYG"),
    NFLGame(id=3, game_id_str="mnf", season=2026, week=4, game_date=SUN + timedelta(days=1),
            kickoff_time="20:15", home_team_abbr="SF", away_team_abbr="LAR"),
])
db.add_all([LeagueTeam(id=1, league="cfb", ext_id="1", name="Alabama", abbr="ALA"),
            LeagueTeam(id=2, league="cfb", ext_id="2", name="Auburn", abbr="AUB")])
db.add(LeagueGame(id=10, league="cfb", ext_id="x", season=2026, week=5, game_date=SUN - timedelta(days=1),
                  start_time=datetime(2026, 9, 27, 0, 0, tzinfo=timezone.utc), home_team_id=1, away_team_id=2))
db.commit()
client = TestClient(main.app)


def at(today):
    clock.sports_today = lambda now=None, _t=today: _t


at(SUN)                                   # Sunday evening ET (Monday in UTC)
ids = [g["game_id"] for g in client.get("/schedule?league=nfl").json()]
check("Sunday evening: SNF still listed, finished early game too, MNF ahead", ids, [1, 2, 3])
snf = next(g for g in client.get("/schedule?league=nfl").json() if g["game_id"] == 2)
check("SNF carries its UTC kickoff instant", snf["start_at"], "2026-09-28T00:20:00Z")

at(SUN + timedelta(days=1))               # Monday: SNF has no score yet
ids = [g["game_id"] for g in client.get("/schedule?league=nfl").json()]
check("next day: unfinished SNF stays (live / awaiting result), finished game drops", ids, [2, 3])

at(SUN + timedelta(days=2))
ids = [g["game_id"] for g in client.get("/schedule?league=nfl").json()]
check("two days on it's gone even without a score (grace is one day)", 2 in ids, False)

at(SUN)
cfb = client.get("/leagues/cfb/schedule").json()
check("CFB Saturday night game still listed on Sunday until it has a score",
      [g["game_id"] for g in cfb], [10])
check("CFB kickoff_time is Eastern (8:00pm), not the UTC hour",
      (cfb[0]["kickoff_time"], cfb[0]["start_at"]), ("20:00", "2026-09-27T00:00:00Z"))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
