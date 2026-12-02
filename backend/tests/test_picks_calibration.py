"""CFB / soccer Top Picks calibration check (analysis/picks_calibration_check.py): who is replayed, the live filters, the rule."""
import os
import sys
from datetime import date, timedelta

DB = "/tmp/fieldday_picks_cal.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if os.path.exists(DB):
    os.remove(DB)

from analysis import picks_calibration_check as pc  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import SessionLocal, engine  # noqa: E402
from gamelines import props  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- the live filters ----------------------------------------------------------------------------------
sog = props.market("nhl", "SHOTS_ON_GOAL")
form = lambda vals: [{"value": v} for v in vals]  # noqa: E731
check("model well over recent form: an OVER, at the .5 line nearest the last-10 average (the live rule)",
      pc.replay_pick(sog, {"mean": 4.0, "var": 2.0, "recent_games": form([2.0] * 10)})[::2], ("OVER", 2.5))
check("gap under 0.15 sd: no pick", pc.replay_pick(sog, {"mean": 2.45, "var": 4.0, "recent_games": form([2.0] * 10)}),
      None)
check("no recent production, no line: no pick",
      pc.replay_pick(sog, {"mean": 1.0, "var": 1.0, "recent_games": form([0.0] * 10)}), None)
check("an UNDER below 1.0 isn't offered", pc.replay_pick(sog, {"mean": 0.2, "var": 0.3, "recent_games": form([0.5] * 10)}),
      None)
strong = pc.replay_pick(sog, {"mean": 9.0, "var": 2.0, "recent_games": form([2.0] * 10)})
check("probability capped by the live band (calibrated, at most 85)", strong is None or strong[1] <= 85, True)

# --- who is replayed: primary players only, ranked on games BEFORE this one ------------------------------
Base.metadata.create_all(engine)
db = SessionLocal()
db.add_all([LeagueTeam(id=1, league="nhl", ext_id="1", name="Aaa", abbr="AAA"),
            LeagueTeam(id=2, league="nhl", ext_id="2", name="Bbb", abbr="BBB")])
# Team 1: a starting goalie (usage 60) and a backup who plays one late game; team 2: one goalie.
db.add_all([LeaguePlayer(id=10, league="nhl", ext_id="10", name="Starter", position="G", team_id=1),
            LeaguePlayer(id=11, league="nhl", ext_id="11", name="Backup", position="G", team_id=1),
            LeaguePlayer(id=20, league="nhl", ext_id="20", name="Other", position="G", team_id=2)])
start = date(2025, 10, 5)
for i in range(12):
    d = start + timedelta(days=2 * i)
    db.add(LeagueGame(id=100 + i, league="nhl", ext_id=str(100 + i), season=2025, game_date=d, home_team_id=1,
                      away_team_id=2, home_score=3, away_score=2, completed=True))
    goalie = 11 if i == 11 else 10
    db.add(LeaguePlayerGameStat(league="nhl", game_id=100 + i, player_id=goalie, team_id=1, usage=60,
                                stats={"saves": 25}))
    db.add(LeaguePlayerGameStat(league="nhl", game_id=100 + i, player_id=20, team_id=2, usage=60, stats={}))
db.commit()
picked = pc.sample(db, "nhl", seed=0)
who = {(p[1], p[5]) for p in picked}
check("the starter is primary in his games", (10, 105) in who, True)
check("the backup's one start isn't replayed (he wasn't primary going in)", any(p[1] == 11 for p in picked), False)
check("a team's first game has no history to rank on", any(p[5] == 100 for p in picked), False)
rows, filled = pc.collect(db, "nhl", [p for p in picked if p[1] == 20], log=lambda *_: None)
check("nothing recorded counts as 0 (and is counted)", (filled == len(rows), all(r["zero_filled"] for r in rows)),
      (True, True))
db.close()

# --- the rule --------------------------------------------------------------------------------------------


def rows_for(league, n_games, claimed, hit_rate):
    out = []
    for g in range(n_games):
        for k in range(4):
            out.append({"cluster": [league, 1, g], "market": "M", "prob": claimed,
                        "hit": int((g * 4 + k) % 100 < hit_rate), "direction": "OVER"})
    return out


nhl = rows_for("nhl", 500, 60, 58)
res = pc.evaluate({"cfb": rows_for("cfb", 500, 60, 57), "soccer": rows_for("epl", 500, 60, 40), "nhl": nhl})
check("overconfidence = claimed - hit", round(res["nhl"]["overconf"], 1), 2.0)
check("as good as NHL: on", pc.decision(res["cfb"]), "ON: goes into Top Picks")
check("20 points worse: off", pc.decision(res["soccer"]), "off: more overconfident than NHL")
few = [{"cluster": ["cfb", 1, g], "market": "M", "prob": 60, "hit": g % 2, "direction": "OVER"}
       for g in range(8) for _ in range(4)]           # whole games hit or miss: 50%, very noisy
small = pc.evaluate({"cfb": few, "nhl": nhl})
check("a handful of games: underpowered, not 'worse'", pc.decision(small["cfb"]), "off: underpowered")
check("report renders", "| cfb |" in pc.report(res), True)

# --- the extra-markets check: one decision per market, Bonferroni over seven -----------------------------
check("seven extra markets, each in the engine",
      (len({(g, m) for g, groups in pc.EXTRA_MARKETS.items() for ms in groups.values() for m in ms}),
       all(props.market("cfb" if g == "cfb" else "epl", m) for g, groups in pc.EXTRA_MARKETS.items()
           for ms in groups.values() for m in ms)), (pc.EXTRA_DECISIONS, True))


def market_rows(market, n_games, claimed, hit_rate):
    return [dict(r, market=market) for r in rows_for("cfb", n_games, claimed, hit_rate)]


ex = pc.evaluate_extra({"cfb": market_rows("PASS_ATTEMPTS", 500, 60, 58) + market_rows("PASSING_TDS", 500, 60, 40)
                        + [dict(r, market="RUSHING_ATTEMPTS") for r in few]}, nhl)
dec = {r["market"]: r for r in ex}
check("as good as NHL: on", dec["PASS_ATTEMPTS"]["bound"] <= pc.MARGIN, True)
check("much worse: off, and powered", (dec["PASSING_TDS"]["bound"] > pc.MARGIN, dec["PASSING_TDS"]["mde"] <= pc.MARGIN),
      (True, True))
check("a handful of games: underpowered", dec["RUSHING_ATTEMPTS"]["mde"] > pc.MARGIN, True)
txt = pc.report_extra(ex, nhl)
check("the extra report names each decision",
      ("ON: goes into Top Picks" in txt, "off: more overconfident than NHL" in txt, "off: underpowered" in txt),
      (True, True, True))

# --- what the 2 Dec 2026 run decided (docs/ABSENCE-ANALYSIS-PLAN.md) ----------------------------------------
sys.modules.setdefault("nfl_data_py", __import__("types").ModuleType("nfl_data_py"))
import main  # noqa: E402

# The extra-markets run (same day): everything passed except CFB passing TDs (underpowered).
PASSED_EXTRA = {g: tuple(m for m in ms if m != "PASSING_TDS")
                for grp in ("cfb", "soccer") for g, ms in pc.EXTRA_MARKETS[grp].items()}
for grp in ("cfb", "soccer"):
    want = {g: list(m) + list(PASSED_EXTRA.get(g, ())) for g, m in pc.PICK_MARKETS[grp].items()}
    check(f"{grp}: live with exactly the markets that passed (or were overridden)",
          {g: main.GAMELINES_PICK_MARKETS.get(g) for g in pc.PICK_MARKETS[grp]}, want)
check("passing TDs is tracked, not picked", "PASSING_TDS" in main.GAMELINES_PICK_MARKETS["passer"], False)
check("NHL is still the benchmark the check replays",
      {g: main.GAMELINES_PICK_MARKETS.get(g) for g in pc.PICK_MARKETS["nhl"]},
      {g: list(m) for g, m in pc.PICK_MARKETS["nhl"].items()})

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
