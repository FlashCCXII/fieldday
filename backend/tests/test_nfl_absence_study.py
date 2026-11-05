"""The NFL absence study finds what a simulated league was built to contain (docs/ABSENCE-ANALYSIS-PLAN.md)."""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analysis import nfl_absence_study as st  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def poisson(rng, lam):
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


# Simulated league: WR1 out -> WR2 +1.5, WR3 +1.0, TE +0.5 targets, a player
# with no history gets 2, and the team throws 3 fewer targets in total.
rng = random.Random(3)
BASE = {"QB": 0, "WR1": 8, "WR2": 6, "WR3": 4, "TE1": 5, "RB1": 3}
GAIN = {"WR2": 1.5, "WR3": 1.0, "TE1": 0.5}
pos = {}
team_games = {}
gid = 0
for t in range(32):
    team = f"T{t}"
    for role in list(BASE) + ["PS"]:
        pos[f"{team}-{role}"] = "QB" if role == "QB" else "RB" if role == "RB1" else "TE" if role == "TE1" else "WR"
    games = []
    for season in (2022, 2023, 2024, 2025):
        out_left = 0
        for week in range(1, 18):
            gid += 1
            if out_left == 0 and week > 4 and rng.random() < 0.12:
                out_left = rng.choice([1, 2, 3])
            wr1_out = out_left > 0
            out_left = max(0, out_left - 1)
            players = {}
            for role, b in BASE.items():
                pid = f"{team}-{role}"
                if role == "WR1" and wr1_out:
                    continue
                lam = b + (GAIN.get(role, 0.0) if wr1_out else 0.0)
                players[pid] = {"tgt": poisson(rng, lam) if lam else 0, "rush": 15 if role == "RB1" else 0,
                                "pass": 34 if role == "QB" else 0, "snaps": 50}
            if wr1_out:
                players[f"{team}-PS"] = {"tgt": poisson(rng, 2.0), "rush": 0, "pass": 0, "snaps": 30}
            games.append({"season": season, "week": week, "game": gid, "team": team, "opp": f"T{(t + 1) % 32}",
                          "home": week % 2 == 0, "spread": rng.gauss(0, 4), "total": 45.0,
                          "pass_yds_allowed": 220.0, "players": players})
    team_games[team] = games

team_rows, rec_rows = st.frame(team_games, pos)
ev = st.event_counts(team_rows)
check("events: WR1 absences found, split by absence-game number", (ev[("WR1", "1")] > 50, ev[("WR1", "2")] > 0), (True, True))
wr1 = sum(v for (t, _), v in ev.items() if t == "WR1")
check("events: a WR1 out for several games mostly stays the WR1 (per-game-played ranking; rank noise only)",
      wr1 / sum(ev.values()) >= 0.75, True)
first_out = next(r for r in team_rows if "WR1" in r["out"])
check("the absent WR1 is never a recipient row", any(r["player"].endswith("WR1") and r["game"] == first_out["game"] for r in rec_rows), False)

vol = st.fe_regression(team_rows, "y_tgt", reps=100)
c = vol["WR1_out"]
check("team volume: the 3-target drop is found, CI excludes 0", (c["hi"] < 0, -5 < c["coef"] < -1.5), (True, True))
check("a tier that's never out has no events", vol["TE1_out"]["n_events"], 0)

rep = st.replacement_accounting(team_rows)
check("replacements: no-history players take a visible share when WR1 is out", (rep["diff"] > 0.05, rep["lo"] > 0), (True, True))

res = st.run(team_rows, rec_rows)
v1, v2 = res["variants"][("primary: game 1", "V1")], res["variants"][("primary: game 1", "V2")]
check("walk-forward scores only seasons with two earlier ones", res["test_seasons"], [2024, 2025])
check("V2 (share x volume) beats own average on the game-1 slice", (v2["dev_gain"] > 0, v2["lower_one_sided"] > 0), (True, True))
check("the decision rule says PASSES for V2", st.decide(v2), "PASSES the plan's rule")
check("MDE and team-game clusters are reported", (v1["clusters"] < v1["n"], v1["mde_targets"] > 0), (True, True))
text = st.report(res)
check("report covers every section", all(s in text for s in ("### 1.", "### 3.", "### 5.", "### 2 + 6.")), True)

ej = st.effects_json(team_rows, rec_rows)
check("engine coefficients: one set per season, each trained only on earlier seasons",
      (sorted(ej["by_season"]), "WR1|WR2|new" in ej["latest"]["share"], "WR1|new" in ej["latest"]["vol"]),
      (["2024", "2025", "2026"], True, True))

# Underpowered is not "no effect".
tiny = {"n": 20, "clusters": 10, "mde_targets": 1.4, "lower_one_sided": -0.1}
check("a weak test is called underpowered, not a fail", st.decide(tiny).startswith("underpowered"), True)

print(f"\n{'=' * 60}")
for n, g, w in FAIL:
    print(f"FAIL {n}: got {g!r}, want {w!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
