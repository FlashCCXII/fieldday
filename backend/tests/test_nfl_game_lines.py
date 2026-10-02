"""
NFL game lines anchored on the posted market line (football/game_lines.py).

Why: the game-lines backtest showed the book beats the model on spreads and
totals, and the model's disagreement carries no information. So a posted line
is the projection; the model's number is secondary and labelled.

What must hold:
  1. Sign: nflverse's spread_line is the HOME margin. Home team gets +spread,
     away team -spread - the inversion bug from the environment layer must
     not reappear here.
  2. With a line: projected = market, line_source = "market", fair = posted
     number exactly, model_estimate still present.
  3. Without a line: falls back to the model, line_source = "model".
  4. Spreads can go negative, and every ladder rung matches the single-line
     price (the stepper and a tracked bet can't disagree).
  5. Moneyline ignores direction, like its settlement does.
"""
import os
import sys
import types
from datetime import date, timedelta

DB = "/tmp/fieldday_nflgamelines.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))
if os.path.exists(DB):
    os.remove(DB)

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from database.base import Base  # noqa: E402
from database.db_updater import engine, SessionLocal  # noqa: E402
from football import game_lines  # noqa: E402
from football.models import NFLGame, NFLTeam, NFLTeamGameStats  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append((name, got, want))


Base.metadata.create_all(engine)
db = SessionLocal()
TODAY = date.today()
db.add_all([NFLTeam(id=1, team_abbr="KC", team_name="Chiefs"),
            NFLTeam(id=2, team_abbr="DEN", team_name="Broncos")])
for i in range(10):
    gid = 100 + i
    home_kc = i % 2 == 0
    db.add(NFLGame(id=gid, game_id_str=f"h{i}", season=2026, week=i + 1,
                   game_date=TODAY - timedelta(days=7 * (10 - i)),
                   home_team_abbr="KC" if home_kc else "DEN",
                   away_team_abbr="DEN" if home_kc else "KC",
                   home_score=24, away_score=20))
    for tid, pf in ((1, 30), (2, 17)):
        db.add(NFLTeamGameStats(team_id=tid, game_id=gid, points_for=pf, points_against=47 - pf))
# Upcoming: KC at home, favoured by 3, total 44.5 (nflverse: +3 = home favoured).
db.add(NFLGame(id=500, game_id_str="next", season=2026, week=11,
               game_date=TODAY + timedelta(days=3), home_team_abbr="KC", away_team_abbr="DEN",
               spread_line=3.0, total_line=44.5))
db.commit()
client = TestClient(main.app)


def team(tid, opp, home, prop, extra=""):
    return client.post(f"/nfl/projections/team?team_id={tid}&opponent_team_id={opp}"
                       f"&is_home={'true' if home else 'false'}&prop_type={prop}{extra}").json()


# === 1. Sign =========================================================================
print("--- sign ---")
m_home = game_lines.market_for(db, 1, 2, True)
m_away = game_lines.market_for(db, 2, 1, False)
check("home team gets +spread (nflverse: positive = home favoured)", m_home["margin"], 3.0)
check("away team gets -spread", m_away["margin"], -3.0)
check("implied team points", (m_home["team_points"], m_home["opponent_points"]), (23.75, 20.75))
check("wrong home/away finds no fixture", game_lines.market_for(db, 1, 2, False), None)

# === 2. Anchored on the market (GAME_LINE_CENTRE = "market") ==========================
print("--- market-anchored ---")
from gamelines import pricing as _pricing  # noqa: E402
_pricing.GAME_LINE_CENTRE = "market"
spread = team(1, 2, True, "SPREAD")
check("spread headline is the market", (spread["projected_stat"], spread["line_source"]), (3.0, "market"))
check("fair line is the posted number exactly (not the 2.5 rung)", spread["fair_line"], 3.0)
check("market_line reported", spread["market_line"], 3.0)
check("model estimate still reported", isinstance(spread["model_estimate"], float), True)
check("model estimate is the model's own (much bigger) margin, not the market's",
      spread["model_estimate"] > 10, True)
check("away view mirrors", team(2, 1, False, "SPREAD")["projected_stat"], -3.0)
total = team(1, 2, True, "COMBINED_SCORE")
check("total is the market", (total["projected_stat"], total["fair_line"]), (44.5, 44.5))
pts = team(1, 2, True, "TEAM_POINTS")
close("team points = implied team total", pts["projected_stat"], 23.75, 0.051)
check("team points: source market", pts["line_source"], "market")
at_line = team(1, 2, True, "SPREAD", "&line=3.0&direction=OVER")
check("at the market number it's a coin flip", at_line["likelihood"]["percentage"], 50)

# === 2b. Centred on our own projection (the live setting, Oct 2026) ===================
print("--- model-centred ---")
_pricing.GAME_LINE_CENTRE = "model"
ms = team(1, 2, True, "SPREAD")
check("model mode: headline is our projection, not the posted line",
      (ms["line_source"], ms["projected_stat"] == ms["model_estimate"]), ("model", True))
check("model mode: the posted line is still reported to bet against", ms["market_line"], 3.0)
check("model mode: at the posted line the probability is OUR view (not 50)",
      team(1, 2, True, "SPREAD", "&line=3.0&direction=OVER")["likelihood"]["percentage"] > 50, True)
_pricing.GAME_LINE_CENTRE = "market"

# === 3. Ladder: negatives, and rung == single-line price ==============================
print("--- ladder ---")
away = team(2, 1, False, "SPREAD")
L = away["ladder"]
check("spread ladder reaches negative lines", L["start"] < 0, True)
for idx in (0, len(L["over_pct"]) // 2, len(L["over_pct"]) - 1):
    line = L["start"] + idx * L["step"]
    for d, key in (("OVER", "over_pct"), ("UNDER", "under_pct")):
        single = team(2, 1, False, "SPREAD", f"&line={line}&direction={d}")
        check(f"rung {line} {d} == single-line price", single["likelihood"]["percentage"], L[key][idx])

# === 4. Moneyline ===================================================================
print("--- moneyline ---")
ml_over = team(1, 2, True, "MONEYLINE", "&line=0.5&direction=OVER")
ml_under = team(1, 2, True, "MONEYLINE", "&line=0.5&direction=UNDER")
check("moneyline ignores direction (as settlement does)",
      ml_over["likelihood"]["percentage"], ml_under["likelihood"]["percentage"])
check("a 3-point favourite is a modest favourite", 55 <= ml_over["likelihood"]["percentage"] <= 62, True)
check("winner is the market favourite", ml_over["analysis"]["winner_name"], "Chiefs")
check("moneyline keeps its old shape", ml_over["projected_stat"], 0.0)

# === 5. No posted line -> the model ===================================================
print("--- no line ---")
db.query(NFLGame).filter(NFLGame.id == 500).update({"spread_line": None, "total_line": None})
db.commit()
model_only = team(1, 2, True, "SPREAD")
check("without a line the source is the model", model_only["line_source"], "model")
check("and the headline is the model's margin", model_only["projected_stat"], model_only["model_estimate"])
check("no market_line", model_only["market_line"], None)
check("still priced (ladder present)", bool(model_only["ladder"]), True)

db.close()
print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
os.remove(DB)
sys.exit(1 if FAIL else 0)
