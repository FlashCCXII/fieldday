"""
CFBD source and CFB seeder, offline (fake client serving the documented shapes).

The spread sign gets the most attention because it's the bug this project has
already shipped once (nflverse's spread_line, read backwards for months):

  1. formattedSpread decides: "Alabama -7" with Alabama at home = home +7;
     with Alabama away = home -7; "+" numbers mean the underdog.
  2. The seeder REFUSES a season whose implied margins correlate negatively
     with results, and stores nothing for it.
  3. Reseeding is an upsert: ids survive, so bets pointing at games do too.
"""
import os
import random
import sys
import types

DB = "/tmp/fieldday_cfb.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

from gamelines import cfb_source as src  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# === 1. Parsers ======================================================================
print("--- parsers ---")
H, A = "Alabama", "Auburn"
check("home named, minus = home favoured",
      src.home_margin_from_line({"formattedSpread": "Alabama -7"}, H, A), 7.0)
check("away named, minus = away favoured",
      src.home_margin_from_line({"formattedSpread": "Auburn -3.5"}, H, A), -3.5)
check("home named with plus = home underdog",
      src.home_margin_from_line({"formattedSpread": "Alabama +2.5"}, H, A), -2.5)
check("multi-word team names parse",
      src.home_margin_from_line({"formattedSpread": "Texas A&M -10"}, "Texas A&M", "LSU"), 10.0)
check("pick'em", src.home_margin_from_line({"formattedSpread": "PK"}, H, A), 0.0)
check("no formatted spread: `spread` is the home book number",
      src.home_margin_from_line({"spread": -6.0}, H, A), 6.0)
check("formattedSpread wins over a contradicting spread field",
      src.home_margin_from_line({"formattedSpread": "Alabama -7", "spread": 7.0}, H, A), 7.0)
check("nothing usable", src.home_margin_from_line({}, H, A), None)

lines = [{"provider": "Bovada", "formattedSpread": "Alabama -6.5", "overUnder": 50.5},
         {"provider": "consensus", "formattedSpread": "Alabama -7", "overUnder": 51}]
check("consensus preferred over a single book", src.pick_line(lines, H, A),
      {"home_margin": 7.0, "total": 51.0, "provider": "consensus"})
check("FBS filter", (src.involves_fbs({"homeClassification": "fcs", "awayClassification": "fbs"}),
                     src.involves_fbs({"homeClassification": "fcs", "awayClassification": "fcs"})),
      (True, False))
check("sign check: too few games says nothing", src.sign_check([(1, 2)] * 5), None)
# The first production run died on a secret pasted with a trailing newline.
check("key: trailing newline/space stripped", src.clean_key("abc123\n "), "abc123")
check("key: pasted 'Bearer ' prefix removed", src.clean_key("Bearer abc123"), "abc123")
check("key: header-safe after cleaning",
      src.CFBDClient(key=" Bearer abc123\r\n", session=object()).key, "abc123")

# === 2. Seeder against a fake CFBD ====================================================
print("--- seeder ---")
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from database import cfb_seeder  # noqa: E402
from gamelines.models import LeagueGame, LeagueTeam  # noqa: E402

Base.metadata.create_all(engine)
TEAMS = [(1, "Alabama", "fbs"), (2, "Auburn", "fbs"), (3, "Georgia", "fbs"),
         (4, "Furman", "fcs"), (5, "Tiny State", "fcs")]
rng = random.Random(7)


TRUE_MARGINS = {}


def fake_season(season, invert=False):
    games, lines = [], []
    gid = season * 1000
    for week in range(1, 13):
        for (hi, hn, hc), (ai, an, ac) in ((TEAMS[0], TEAMS[1]), (TEAMS[2], TEAMS[3]),
                                           (TEAMS[1], TEAMS[2]), (TEAMS[4], TEAMS[3])):
            gid += 1
            true_margin = rng.uniform(-20, 20)
            TRUE_MARGINS[str(gid)] = true_margin
            hp = max(0, round(28 + true_margin / 2 + rng.gauss(0, 8)))
            ap = max(0, round(28 - true_margin / 2 + rng.gauss(0, 8)))
            games.append({"id": gid, "season": season, "week": week, "seasonType": "regular",
                          "startDate": f"{season}-09-{min(28, week * 2):02d}T19:00:00Z",
                          "completed": True, "neutralSite": False, "conferenceGame": True,
                          "homeId": hi, "homeTeam": hn, "homeClassification": hc,
                          "homeConference": "SEC", "homePoints": hp,
                          "awayId": ai, "awayTeam": an, "awayClassification": ac,
                          "awayConference": "SEC", "awayPoints": ap})
            fav, num = (hn, -abs(true_margin)) if true_margin > 0 else (an, -abs(true_margin))
            if invert:                          # the bug: favourite named the wrong way
                fav = an if fav == hn else hn
            lines.append({"id": gid, "homeTeam": hn, "awayTeam": an,
                          "lines": [{"provider": "consensus",
                                     "formattedSpread": f"{fav} {round(num * 2) / 2}",
                                     "overUnder": 55.5}]})
    return games, lines


class FakeClient:
    """One generated season per client, shared by /games and /lines - the
    real API's two endpoints describe the same games."""
    def __init__(self, invert=False):
        self.calls, self.invert, self.cache = 0, invert, {}

    def get(self, path, **params):
        self.calls += 1
        season = params.get("year")
        if season not in self.cache:
            self.cache[season] = fake_season(season, self.invert)
        games, lines = self.cache[season]
        if path == "/games":
            return games
        if path == "/lines":
            return lines
        if path == "/teams/fbs":
            return [{"id": 1, "school": "Alabama", "abbreviation": "ALA", "color": "#9e1b32",
                     "alternateColor": "#ffffff", "logos": ["http://x/ala.png"],
                     "classification": "fbs", "conference": "SEC"}]
        raise AssertionError(path)


db = SessionLocal()
client = FakeClient()
rng.seed(7)
summary = cfb_seeder.seed_season(db, client, 2025, log=lambda *_: None)
check("three calls per season", client.calls, 3)
check("FCS-only game skipped", summary["games"], 36)        # 4 per week x 12, minus 12 FCS v FCS
check("every stored game has a line", summary["with_line"], 36)
check("sign check passes on correctly read lines", summary["sign_corr"] > 0.5, True)
bama = db.query(LeagueTeam).filter_by(league="cfb", ext_id="1").one()
check("FBS branding merged", (bama.abbr, bama.color, bama.logo_url), ("ALA", "#9e1b32", "http://x/ala.png"))
check("FCS opponent created from games", db.query(LeagueTeam).filter_by(ext_id="4").one().classification, "fcs")
stored = db.query(LeagueGame).filter_by(league="cfb").all()
check("every stored margin is home-positive: its sign matches the true favourite",
      all((g.market_home_margin > 0) == (TRUE_MARGINS[g.ext_id] > 0)
          for g in stored if abs(TRUE_MARGINS[g.ext_id]) >= 0.5), True)

ids_before = sorted(x.id for x in db.query(LeagueGame).all())
rng.seed(7)
cfb_seeder.seed_season(db, FakeClient(), 2025, log=lambda *_: None)
ids_after = sorted(x.id for x in db.query(LeagueGame).all())
check("reseed is an upsert: same ids, no duplicates", ids_after, ids_before)

rng.seed(11)
try:
    cfb_seeder.seed_season(db, FakeClient(invert=True), 2024, log=lambda *_: None)
    check("inverted lines are refused", "no error", "SignCheckFailed")
except cfb_seeder.SignCheckFailed:
    check("inverted lines are refused", True, True)
check("and nothing from that season was stored",
      db.query(LeagueGame).filter_by(season=2024).count(), 0)

check("full backfill is 3 seasons back + current (NIL-era turnover)",
      cfb_seeder.full_seasons(__import__("datetime").date(2026, 9, 22)), [2023, 2024, 2025, 2026])
check("season naming: January belongs to last autumn",
      (cfb_seeder.current_season(__import__("datetime").date(2027, 1, 5)),
       cfb_seeder.current_season(__import__("datetime").date(2026, 9, 22))), (2026, 2026))

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
