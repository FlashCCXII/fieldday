"""
The projection archive and Past weeks (item 18, backend/history/).

Pins the rules that make the archive honest: snapshots are written ahead of
time for every bookable player (not on demand), never rewritten, scored on the
last pre-kickoff snapshot, DNPs excluded from error metrics, and reconstructed
weeks use point-in-time inputs and are labelled.
"""
import os
import sys
import types
from datetime import date, datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import main  # noqa: E402,F401
from database.base import Base  # noqa: E402
from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats, NFLTeam  # noqa: E402
from football.projection_engine import get_nfl_player_projection  # noqa: E402
from history import archive, report  # noqa: E402
from history.models import ProjectionSnapshot as S  # noqa: E402

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()
PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


TODAY = date.today()
db.add_all([
    NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
    NFLTeam(id=2, team_abbr="DEN", team_name="Broncos"),
    NFLPlayer(id="wr1", display_name="Steady Receiver", position="WR", team_abbr="KC"),
    NFLPlayer(id="wr2", display_name="Trending Receiver", position="WR", team_abbr="KC"),
    NFLPlayer(id="qb1", display_name="Starting QB", position="QB", team_abbr="DEN"),
    NFLPlayer(id="wr3", display_name="Den Receiver", position="WR", team_abbr="DEN"),
])
for i in range(10):
    gid = 500 + i
    db.add(NFLGame(id=gid, game_id_str=f"h{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=(10 - i) * 7),
                   home_team_abbr="KC", away_team_abbr="DEN", home_score=24, away_score=20))
    db.add(NFLPlayerGameStats(player_id="wr1", game_id=gid, team_abbr="KC", receptions=5,
                              receiving_yards=60.0, targets=7, offense_snaps=55))
    db.add(NFLPlayerGameStats(player_id="wr2", game_id=gid, team_abbr="KC", receptions=2 + i,
                              receiving_yards=15.0 + i * 12, targets=3 + i, offense_snaps=30 + i * 3))
    db.add(NFLPlayerGameStats(player_id="wr3", game_id=gid, team_abbr="DEN", receptions=4,
                              receiving_yards=50.0, targets=6, offense_snaps=50))
    db.add(NFLPlayerGameStats(player_id="qb1", game_id=gid, team_abbr="DEN", pass_attempts=32,
                              pass_completions=21, passing_yards=250.0, passing_tds=2, offense_snaps=65))
db.add(NFLGame(id=900, game_id_str="upcoming", season=2026, week=11,
               game_date=TODAY + timedelta(days=3), home_team_abbr="KC", away_team_abbr="DEN"))
db.commit()
quiet = lambda *a, **k: None  # noqa: E731

# --- 1. scheduled snapshots: every bookable player, fixed markets -------------------------------
NOW = datetime.utcnow()
out = archive.snapshot_upcoming(db, days=10, now=NOW, log=quiet)
rows = db.query(S).filter(S.game_id == 900).all()
check("snapshots written for the upcoming game", out["written"] > 0 and out["written"] == len(rows), True)
check("every bookable player, not just ones someone opened",
      {r.player_id for r in rows}, {"wr1", "wr2", "wr3", "qb1"})
check("the position's market set", sorted({r.market for r in rows if r.player_id == "qb1"}),
      sorted(archive.ARCHIVE_MARKETS["QB"]))
r0 = next(r for r in rows if r.player_id == "wr1" and r.market == "RECEIVING_YARDS")
check("line from recent form when nothing's posted", (r0.line, r0.line_source), (60.5, "recent"))
check("probabilities, range, model version and kind stored",
      (r0.p_over is not None and abs(r0.p_over + r0.p_under - 100) < 0.2, r0.lower < r0.projected < r0.upper,
       bool(r0.model_version), r0.kind, r0.week), (True, True, True, "live", 11))
check("an unchanged re-run writes nothing", archive.snapshot_upcoming(db, days=10, log=quiet)["written"], 0)

# --- 2. actuals: immutable projections, DNPs excluded ---------------------------------------------
before = {(r.player_id, r.market): r.projected for r in rows}
g = db.get(NFLGame, 900)
g.home_score, g.away_score = 27, 17
db.add(NFLPlayerGameStats(player_id="wr1", game_id=900, team_abbr="KC", receptions=7,
                          receiving_yards=95.0, targets=9, offense_snaps=58, receiving_tds=1))
db.add(NFLPlayerGameStats(player_id="wr2", game_id=900, team_abbr="KC", receptions=3,
                          receiving_yards=30.0, targets=5, offense_snaps=40))
db.add(NFLPlayerGameStats(player_id="qb1", game_id=900, team_abbr="DEN", pass_attempts=30,
                          pass_completions=20, passing_yards=210.0, passing_tds=1, offense_snaps=62))
# wr3 never played: no row at all.
db.commit()
archive.fill_actuals(db, log=quiet)
rows = db.query(S).filter(S.game_id == 900).all()
check("projections untouched by settling", {(r.player_id, r.market): r.projected for r in rows}, before)
r0 = next(r for r in rows if r.player_id == "wr1" and r.market == "RECEIVING_YARDS")
check("actual filled from the box score", r0.actual, 95.0)
check("anytime TD counted like the bet settles", next(r for r in rows if r.player_id == "wr1"
                                                     and r.market == "ANYTIME_TD").actual, 1.0)
w3 = [r for r in rows if r.player_id == "wr3"]
check("no row = DNP, no actual", all(r.dnp and r.actual is None for r in w3), True)

# --- 3. the week report ------------------------------------------------------------------------------
# A snapshot written AFTER kickoff must never be the one scored.
late = S(**{c.name: getattr(r0, c.name) for c in S.__table__.columns if c.name != "id"})
late.projected, late.generated_at = 999.0, NOW + timedelta(hours=2)
for r in rows:
    r.kickoff_at = NOW + timedelta(hours=1)
late.kickoff_at = NOW + timedelta(hours=1)
db.add(late)
db.commit()
rep = report.week_report(db, "nfl", 2026, 11)
mine = [r for r in rep["rows"] if r["player_id"] == "wr1" and r["market"] == "RECEIVING_YARDS"]
check("one row per player-market: the last PRE-kickoff snapshot", [r["projected"] for r in mine],
      [round(before[("wr1", "RECEIVING_YARDS")], 1)])
check("diff and hit computed", (mine[0]["diff"] == round(95.0 - mine[0]["projected"], 1), mine[0]["hit"] is not None),
      (True, True))
sc = rep["scorecard"]
check("DNPs counted separately and excluded from MAE", (sc["dnp"], sc["overall"]["n"]),
      (len(w3), len(rows) - len(w3)))
check("small samples flagged, not headlined", sc["overall"]["small"], True)
check("calibration buckets and range coverage present",
      (len(sc["calibration"]), sc["range"]["nominal"]), (5, 68.3))
check("split by market, position and consistency tier",
      ("RECEIVING_YARDS" in sc["by_market"], "WR" in sc["by_position"], bool(sc["by_consistency"])), (True, True, True))
check("games listed in kickoff order with how they did",
      [(g["matchup"], g["projections"] > 0, g["away_score"], g["home_score"]) for g in rep["games"]],
      [("DEN @ KC", True, 17, 27)])
check("a played game is flagged final as soon as it's graded", [(g["final"], g["settled"] > 0) for g in rep["games"]],
      [(True, True)])
check("rows run away side first, then home", rep["rows"][0]["team_abbr"], "DEN")
check("weeks list", [(w["season"], w["week"], w["live"] > 0) for w in report.weeks(db, "nfl")], [(2026, 11, True)])

# --- 4. reconstructed weeks ------------------------------------------------------------------------------
n = archive.reconstruct_week(db, 2026, 10, log=quiet)
rec = db.query(S).filter(S.week == 10).all()
check("reconstructed rows written and labelled", (n > 0, {r.kind for r in rec}, {r.run for r in rec}),
      (True, {"reconstructed"}, {"backfill"}))
g10 = db.get(NFLGame, 509)
want = get_nfl_player_projection(db, "wr2", 2, "RECEIVING_YARDS", True, as_of=g10.game_date).projected_stat
got = next(r for r in rec if r.player_id == "wr2" and r.market == "RECEIVING_YARDS")
check("point-in-time: projected as of the game date (its own result unseen)", got.projected, want)
check("settled straight away", got.actual, 15.0 + 9 * 12)
check("a game with live snapshots is never reconstructed over",
      archive.reconstruct_week(db, 2026, 11, log=quiet), 0)
check("week 11 still all live", {r.kind for r in db.query(S).filter(S.week == 11)}, {"live"})
rep10 = report.week_report(db, "nfl", 2026, 10)
check("report says it's reconstructed", (rep10["kinds"], rep10["scorecard"]["reconstructed"] > 0),
      (["reconstructed"], True))

# --- 5. the regular-user view and the admin scorecard (23e) ---------------------------------------
pub = report.public_week(db, "nfl", 2026, 11)
names = [p["name"] for g in pub["games"] for p in g["players"]]
check("one card per player (never repeated across rows)", len(names), len(set(names)))
check("no acronyms or internal counts in the public view",
      any(k in str(pub) for k in ("'mae'", "'bias'", "calibration", "'graded'", "awaiting")), False)
chip = next(c for g in pub["games"] for p in g["players"] for c in p["chips"])
check("chips carry plain fields", set(chip), {"market", "outcome", "expected", "actual", "line", "side", "chance", "top"})
check("summary counts hits out of graded", set(pub["summary"]["all"]), {"hits", "n", "small"})
check("weeks before Top Picks were flagged are labelled honestly", pub["top_label"] in ("Top Picks", "Our strongest calls"), True)
os.environ["ADMIN_UIDS"] = "uid-admin"
from fastapi import HTTPException  # noqa: E402
from core.models import User  # noqa: E402
from history import routes as history_routes  # noqa: E402
db.add_all([User(id=901, email="a@x", firebase_uid="uid-admin"), User(id=902, email="b@x", firebase_uid="uid-reg")])
db.commit()
try:
    main.admin_history_week(season=2026, week=11, league="nfl", db=db, current_user=db.get(User, 902))
    check("admin scorecard: non-admin gets 403", "allowed", 403)
except HTTPException as exc:
    check("admin scorecard: non-admin gets 403", exc.status_code, 403)
adm = main.admin_history_week(season=2026, week=11, league="nfl", db=db, current_user=db.get(User, 901))
check("admin scorecard: admin gets the full scorecard", "calibration" in adm["scorecard"], True)
check("public endpoint has no scorecard",
      "scorecard" in history_routes.history_week(season=2026, week=11, league="nfl", db=db), False)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
