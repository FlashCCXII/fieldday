"""Item 27a/27d: injury feed parsing, append-only versions, matching, and the gate on featured picks."""
import os
import sys
import types
from datetime import datetime, timezone

DB = "/tmp/fieldday_availability_feed.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402,F401  (registers every model)
from availability import espn, poller, status, store  # noqa: E402
from availability.models import PlayerAvailability as PA  # noqa: E402
from basketball.models import Player  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines.models import LeaguePlayer  # noqa: E402
from hub.cache import HubCache  # noqa: E402
from core import heavy  # noqa: E402

rebuilds = []
heavy.spawn = rebuilds.append          # background rebuilds are recorded, not run

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def entry(pid, name, st, type_name, detail="Ankle", ret="2026-11-04", date="2026-11-01T22:28Z"):
    return {"id": f"x{pid}", "status": st, "date": date, "shortComment": f"{name} note",
            "type": {"name": type_name, "description": st.lower()},
            "details": {"type": detail, "side": "Left", "returnDate": ret},
            "athlete": {"displayName": name, "links": [{"href": f"https://www.espn.com/nba/player/_/id/{pid}/x"}]}}


FEED = {"injuries": [{"id": "1", "displayName": "Atlanta Hawks", "injuries": [
    entry(4701230, "Jalen Johnson", "Day-To-Day", "INJURY_STATUS_DAYTODAY"),
    entry(5149077, "Kingston Flemings", "Suspension", "INJURY_STATUS_SUSPENSION", detail="Suspension"),
    entry(111, "Rest Guy", "Out", "INJURY_STATUS_OUT", detail="Rest"),
    {"id": "bad", "status": "Out", "athlete": {"displayName": "No Id"}},          # no athlete id -> skipped
]}]}

# --- parsing -----------------------------------------------------------------------------------
rows = espn.parse(FEED)
by = {r["source_id"]: r for r in rows}
check("parse: athlete id from the profile link, entries without one skipped", sorted(by), ["111", "4701230", "5149077"])
check("parse: day-to-day", (by["4701230"]["status"], by["4701230"]["label"], by["4701230"]["detail"],
                            str(by["4701230"]["return_date"])), ("DAY_TO_DAY", "Day-To-Day", "Left Ankle", "2026-11-04"))
check("parse: suspension is OUT, reason suspension", (by["5149077"]["status"], by["5149077"]["reason"]), ("OUT", "suspension"))
check("parse: rest reason", by["111"]["reason"], "rest")
check("normalize: IR / IL / questionable / doubtful / probable",
      [espn.normalize("INJURY_STATUS_IR", ""), espn.normalize("", "10-Day-IL"), espn.normalize("", "Questionable"),
       espn.normalize("INJURY_STATUS_DOUBTFUL", ""), espn.normalize("", "Probable"), espn.normalize("", "weird"),
       espn.normalize("INJURY_STATUS_60DAYIL", "60-Day-IL"), espn.normalize("INJURY_STATUS_ACTIVE", "Active")],
      ["OUT", "OUT", "QUESTIONABLE", "DOUBTFUL", "PROBABLE", None, "OUT", "AVAILABLE"])

# --- ingest: append-only versions --------------------------------------------------------------------
Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([Player(id=4701230, full_name="Jalen Johnson"), Player(id=111, full_name="Rest Guy")])
db.add_all([LeaguePlayer(id=7, league="nhl", ext_id="8479", name="Mitch Marner", team_id=1),
            LeaguePlayer(id=8, league="nhl", ext_id="8480", name="Kasperi Kapanen", team_id=2)])
db.add(HubCache(key="picks:all", payload="{}", computed_at=datetime.now(timezone.utc)))
db.commit()

t0 = datetime(2026, 11, 2, 15, tzinfo=timezone.utc)
c1 = store.ingest(db, "nba", rows, now=t0)
check("first ingest: 3 new, 1 unmatched (the suspended rookie isn't in our table)", (c1["new"], c1["unmatched"]), (3, 1))
check("nba: ESPN id is our player id", db.query(PA).filter_by(source_id="4701230").one().player_ref, "4701230")
hub_row = db.query(HubCache).filter_by(key="picks:all").one_or_none()
check("a change that can move a pick: the cached board is kept, marked stale, and one rebuild queued",
      (hub_row is not None, hub_row is not None and (datetime.now(timezone.utc) - hub_row.computed_at.replace(
          tzinfo=timezone.utc)).days > 300, len(rebuilds)), (True, True, 1))
fresh_at = datetime.now(timezone.utc)
hub_row.computed_at = fresh_at
db.commit()
active = dict(rows[0], source_id="999001", player_name="Jalen Johnson", status="AVAILABLE", label="Active")
store.ingest(db, "nba", [*rows, active], now=t0)
check("an 'Active' entry (ESPN's NFL report adds and drops them most polls) leaves the cache alone",
      (db.query(HubCache).filter_by(key="picks:all").one().computed_at.replace(tzinfo=timezone.utc) == fresh_at,
       len(rebuilds)), (True, 1))
db.query(PA).filter_by(source_id="999001").delete()
db.commit()
c2 = store.ingest(db, "nba", rows, now=t0)
check("same report again writes nothing", (c2["unchanged"], db.query(PA).count()), (3, 3))
upd = [dict(r, status="OUT", label="Out") if r["source_id"] == "4701230" else r for r in rows if r["source_id"] != "111"]
c3 = store.ingest(db, "nba", upd, now=t0)
check("status change + drop-off: a new version and a cleared row", (c3["changed"], c3["cleared"]), (1, 1))
hist = [r.status for r in db.query(PA).filter_by(source_id="4701230").order_by(PA.id)]
check("every version kept (append-only)", hist, ["DAY_TO_DAY", "OUT"])
check("cleared row says AVAILABLE", db.query(PA).filter_by(source_id="111").order_by(PA.id.desc()).first().status, "AVAILABLE")

# The poller waits for a second miss before clearing (ESPN drops and restores entries between polls).
flap = [r for r in rows if r["source_id"] == "4701230"]
base = store.ingest(db, "nhl", [dict(flap[0], source_id="f1", player_name="Mitch Marner")], now=t0, clear_after=2)
gone = store.ingest(db, "nhl", [], now=t0, clear_after=2)
check("poller: missing from one poll isn't a clear", (gone["cleared"], db.query(PA).filter_by(source_id="f1").count()), (0, 1))
back = store.ingest(db, "nhl", [dict(flap[0], source_id="f1", player_name="Mitch Marner")], now=t0, clear_after=2)
check("...and coming back writes nothing (no flip recorded)", (back["unchanged"], db.query(PA).filter_by(source_id="f1").count()),
      (1, 1))
store.ingest(db, "nhl", [], now=t0, clear_after=2)
twice = store.ingest(db, "nhl", [], now=t0, clear_after=2)
check("missing from two polls in a row: cleared", (twice["cleared"], db.query(PA).filter_by(source_id="f1").order_by(PA.id.desc()).first().cleared),
      (1, True))

nhl = [{"source_id": "e1", "player_name": "Mitchell Marner", "team": "TOR", "status": "QUESTIONABLE", "label": "Questionable",
        "reason": "injury", "detail": "Knee", "comment": None, "return_date": None, "reported_at": t0},
       {"source_id": "e2", "player_name": "Nobody Here", "team": "TOR", "status": "OUT", "label": "Out",
        "reason": "injury", "detail": None, "comment": None, "return_date": None, "reported_at": t0}]
c4 = store.ingest(db, "nhl", nhl, now=t0)
check("nhl: matched by name (short first name), unknown kept unmatched",
      (db.query(PA).filter_by(source_id="e1").one().player_ref, c4["unmatched"]), ("7", 1))

# --- current status and the gate -----------------------------------------------------------------------
cur = status.current(db, "nba", ["4701230", "111", "999"])
check("current: newest version; available players left out", {k: v["label"] for k, v in cur.items()}, {"4701230": "Out"})
check("classify", [status.classify(x) for x in ("Out", "Out last week", "Doubtful", "Questionable", "Day-to-day",
                                                 "Probable", None)],
      ["out", "out", "uncertain", "uncertain", "uncertain", "ok", "ok"])
check("NFL merge keeps the worse label", (status.worse("Questionable", "Out"), status.worse(None, "Probable")), ("Out", "Probable"))


class P:
    def __init__(self, id, injury_status=None):
        self.id, self.injury_status = id, injury_status


ps = [P(4701230), P(111), P(5, "Questionable")]
status.attach(db, "nba", ps)
check("attach: roster players get the feed's status", [p.injury_status for p in ps], ["Out", None, "Questionable"])
db.add(PA(league="nba", player_ref="5", source_id="5", status="AVAILABLE", label="Active", reported_at=t0, cleared=False))
db.commit()
ps = [P(5, "Questionable"), P(111, "Out")]
status.attach(db, "nba", ps)
check("attach: 'Active' on the live feed clears a weekly Questionable, not an Out", [p.injury_status for p in ps], [None, "Out"])

from core import top_picks as tp  # noqa: E402
from core.schemas import TopPick  # noqa: E402


def cand(pid, game, st):
    pick = TopPick(league="nba", game_id=game, game_date="2026-11-02", matchup="A @ B", player_id=pid, player_name=f"P{pid}",
                   is_home=True, opponent_team_id=1, prop="PTS", line=20.5, direction="OVER", projected=24.0,
                   recent_avg=21.0, gap_sds=0.5, probability=70, status=st)
    return tp.Candidate(player_id=pid, game_id=game, score=0.5, probability=70, pick=pick)


cands = [cand(1, 10, None), cand(2, 11, "Questionable"), cand(3, 12, "Out"), cand(4, 13, "Probable"), cand(5, 14, "Day-to-day")]
res = main._finish_picks(cands, 25, None, with_waiting=True)
check("gate: featured list has only settled players", sorted(p.player_id for p in res["picks"]), [1, 4])
check("gate: uncertain ones wait, Out ones vanish", sorted(p.player_id for p in res["waiting"]), [2, 5])
check("gate: plain call returns just the list", [p.player_id for p in main._finish_picks(cands, 25, None)], [1, 4])

# --- Play of the Day: frozen pick, live news ------------------------------------------------------
from fastapi.testclient import TestClient  # noqa: E402
from hub import play_of_day as potd  # noqa: E402

day = potd._now_et(None).date()
db.add(potd.PlayOfDay(day=day, league="nba", game_id=1, player_id="4701230", player_name="Jalen Johnson",
                      market="PTS", line=20.5, side="OVER", chance=70, projected=23.0, recent_avg=21.0))
db.commit()
play = TestClient(main.app).get("/hub/play-of-the-day").json()["play"]
check("POTD carries the player's status now, classified", (play["status"], play["availability"]), ("Out", "out"))

# --- poller schedule ---------------------------------------------------------------------------------
ET = poller.ET
check("every 10 min from 10:00 ET, hourly overnight",
      (poller.interval(datetime(2026, 11, 2, 19, tzinfo=ET)), poller.interval(datetime(2026, 11, 2, 4, tzinfo=ET))),
      (600, 3600))
os.environ.pop("RENDER", None)
os.environ["AVAILABILITY_POLL"] = "0"
check("off with AVAILABILITY_POLL=0", poller.enabled(), False)
os.environ["AVAILABILITY_POLL"] = ""
os.environ["RENDER"] = "true"
check("on by default on Render", poller.enabled(), True)
os.environ.pop("RENDER")

db.close()
print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
