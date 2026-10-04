"""Social (core/social.py): handles, visibility, follows, stats rules, boards, copy-check."""
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

DB = "/tmp/fieldday_social.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from core import clock, social  # noqa: E402
from core.models import Bet, BetDirection, BetStatus, Sport, User  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from football.models import NFLGame, NFLTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([User(id=1, email="a@x"), User(id=2, email="b@x"), User(id=3, email="c@x"),
            NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"), NFLTeam(id=2, team_abbr="BUF", team_name="Bills")])
db.commit()
who = {"id": 1}
from fastapi import Depends  # noqa: E402


def _current(session=Depends(main.get_db)):
    # The request's own session, as in production - profile edits are
    # committed through it.
    return session.query(User).get(who["id"])


main.app.dependency_overrides[main.get_current_user] = _current
client = TestClient(main.app)


def as_user(i):
    who["id"] = i


# --- handles & visibility ------------------------------------------------------------
check("private by default", client.get("/me/profile").json()["visibility"], "private")
check("bad handle rejected", client.patch("/me/profile", json={"username": "x"}).status_code, 400)
check("handle saved lower-case", client.patch("/me/profile", json={"username": "Sharp_Dan"}).json()["username"], "sharp_dan")
as_user(2)
check("taken handle 409", client.patch("/me/profile", json={"username": "sharp_dan"}).status_code, 409)
client.patch("/me/profile", json={"username": "bob", "visibility": "public"})
as_user(3)
client.patch("/me/profile", json={"username": "cat", "visibility": "followers"})

as_user(2)
_r = client.get("/users/sharp_dan")
check("someone else's private profile: no stats", _r.json().get("stats"), None)
check("and no slips", client.get("/users/sharp_dan/slips").status_code, 403)
check("followers-only hidden to a non-follower", client.get("/users/cat/slips").status_code, 403)
client.post("/users/cat/follow")
check("visible once following", client.get("/users/cat/slips").status_code, 200)
check("search by prefix", [u["username"] for u in client.get("/users/search?q=ca").json()], ["cat"])
check("can't follow yourself", client.post("/users/bob/follow").status_code, 400)

# --- stats rules on bob (public) --------------------------------------------------------
T = clock.sports_today()
mon = T - timedelta(days=T.weekday())
gid = 100
def bet(user, status, day, slip=None, deleted_after=None):
    global gid
    gid += 1
    db.add(NFLGame(id=gid, game_id_str=f"g{gid}", season=2026, week=1, game_date=day,
                   home_team_abbr="KC", away_team_abbr="BUF", home_score=20, away_score=17))
    created = datetime.combine(day, datetime.min.time())
    b = Bet(user_id=user, sport=Sport.FOOTBALL, prop_type="TEAM_POINTS", line=20.5, direction=BetDirection.OVER,
            status=BetStatus[status], is_home=True, opponent_team_id=2, nfl_team_id=1, nfl_game_id=gid,
            created_at=created, settled_at=created + timedelta(hours=20), slip_id=slip or f"s{gid}",
            deleted_at=(created + deleted_after) if deleted_after is not None else None)
    db.add(b)
    return b

# this week: 9 wins, 2 losses, 1 push; a deleted LOSS (after an hour) still counts; a 5-min delete doesn't
for i in range(9):
    bet(2, "WON", mon)
bet(2, "LOST", mon)
bet(2, "PUSH", mon)
bet(2, "LOST", mon, deleted_after=timedelta(hours=1))
bet(2, "LOST", mon, deleted_after=timedelta(minutes=5))
# a 2-leg slip, one leg lost -> one lost slip
bet(2, "WON", mon, slip="par1"); bet(2, "LOST", mon, slip="par1")
# sharp_dan: 1-for-1 this week - below the minimum
bet(1, "WON", mon)
db.commit()

st = social.profile_stats(db, 2)
check("win rate per slip, pushes excluded, deleted-late loss counted, deleted-fast not",
      (st["this_week"]["won"], st["this_week"]["lost"], st["this_week"]["push"], st["this_week"]["win_rate"]), (9, 3, 1, 75))
main._LEADERBOARD_CACHE.clear()
as_user(1)
client.patch("/me/profile", json={"visibility": "public"})
main._LEADERBOARD_CACHE.clear()
board = client.get("/leaderboard").json()
check("leaderboard needs the minimum sample (1-for-1 excluded)", [r["username"] for r in board["weekly"]], ["bob"])

# streak: newest results decide; pushes don't break it
db.query(Bet).filter(Bet.user_id == 2).delete()
db.commit()
for d, s_ in ((mon - timedelta(days=6), "LOST"), (mon - timedelta(days=5), "WON"), (mon - timedelta(days=4), "PUSH"),
              (mon - timedelta(days=3), "WON"), (mon - timedelta(days=2), "WON")):
    bet(2, s_, d)
db.commit()
check("current streak W3 across a push", social.profile_stats(db, 2)["streak"], {"kind": "W", "length": 3})
main._LEADERBOARD_CACHE.clear()
check("hot board lists it", [(r["username"], r["streak"]) for r in client.get("/leaderboard").json()["hot"]], [("bob", 3)])

# --- copy-check ------------------------------------------------------------------------
future = T + timedelta(days=3)
db.add(NFLGame(id=999, game_id_str="f", season=2026, week=5, game_date=future, kickoff_time="13:00",
               home_team_abbr="KC", away_team_abbr="BUF"))
open_bet = Bet(user_id=2, sport=Sport.FOOTBALL, prop_type="TEAM_POINTS", line=24.5, direction=BetDirection.OVER,
               status=BetStatus.PENDING, is_home=True, opponent_team_id=2, nfl_team_id=1, nfl_game_id=999, slip_id="open1")
db.add(open_bet)
db.commit()
started = db.query(Bet).filter(Bet.user_id == 2).first()
res = {r["bet_id"]: r for r in client.post("/copy-check", json={"bet_ids": [open_bet.id, started.id]}).json()}
check("upcoming leg copies", res[open_bet.id]["status"], "ok")
check("finished game can't be copied", res[started.id]["status"], "started")
as_user(3)
client.patch("/me/profile", json={"visibility": "private"})
as_user(1)
cat_bet = bet(3, "PENDING", future); db.commit()
check("copying a private user's bet is refused", client.post("/copy-check", json={"bet_ids": [cat_bet.id]}).status_code, 403)

# --- profile pictures -------------------------------------------------------------
import base64  # noqa: E402
png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
r = client.put("/me/avatar", json={"data": "data:image/png;base64," + base64.b64encode(png).decode()})
check("avatar upload returns a versioned url", (r.status_code, (r.json().get("avatar_url") or "").startswith("/avatars/sharp_dan?v=")), (200, True))
img = client.get("/avatars/sharp_dan")
check("served with its real type and nosniff", (img.status_code, img.headers["content-type"], img.headers["x-content-type-options"]),
      (200, "image/png", "nosniff"))
html = base64.b64encode(b"<script>alert(1)</script>").decode()
check("non-image refused even when labelled image", client.put("/me/avatar", json={"data": "data:image/png;base64," + html}).status_code, 400)
big = base64.b64encode(b"\xff\xd8\xff" + b"\x00" * 400_000).decode()
check("oversized refused", client.put("/me/avatar", json={"data": "data:image/jpeg;base64," + big}).status_code, 413)
client.delete("/me/avatar")
check("removed", client.get("/avatars/sharp_dan").status_code, 404)

# Regression: Game Radar after the leaderboard was cached (shared cache -> 500).
client.get("/leaderboard")
check("Game Radar still loads after the leaderboard", client.get("/board?league=nfl").status_code, 200)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
