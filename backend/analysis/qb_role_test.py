#!/usr/bin/env python3
"""
QB role change: the "starter lookback" test (docs/ABSENCE-ANALYSIS-PLAN.md,
pre-registered 30 Nov 2026).

    DATABASE_URL=sqlite:////tmp/fieldday.sqlite python analysis/qb_role_test.py

Fixed before running (the plan):
  slice     QB player-games, 2023 on: he led his team in pass attempts in its
            previous game, and fewer than half of his last (up to 10, at
            least 3) games were starter games (15+ attempts)
  variants  off (live settings) vs qb_starter_lookback, both as of the game date
  markets   PASSING_YARDS (primary); PASS_COMPLETIONS, PASS_ATTEMPTS, PASSING_TDS
  rule      as test A: MAE improvement 97.5% lower bound > 0 (2,000 resamples of
            team-games) AND calibration not worse by > 1 point; no trimming;
            MDE > 20 yards = underpowered
"""
import os
import sys
from collections import defaultdict
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FIRST_SEASON = 2023
BAR = 15
MARKETS = (("PASSING_YARDS", "passing_yards"), ("PASS_COMPLETIONS", "pass_completions"),
           ("PASS_ATTEMPTS", "pass_attempts"), ("PASSING_TDS", "passing_tds"))
PRIMARY = "PASSING_YARDS"
MDE_LIMIT = 20.0


def slice_rows(db):
    """-> [(stat_row, game, opponent_team_id)] for the pre-registered slice."""
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats as S, NFLTeam
    team_id = dict(db.query(NFLTeam.team_abbr, NFLTeam.id))
    qbs = {pid for (pid,) in db.query(NFLPlayer.id).filter(NFLPlayer.position == "QB")}
    games = {g.id: g for g in db.query(NFLGame).filter(NFLGame.home_score.isnot(None))}
    rows = [r for r in db.query(S).filter(S.player_id.in_(list(qbs))) if r.game_id in games and r.team_abbr]
    by_team = defaultdict(lambda: defaultdict(list))
    by_player = defaultdict(list)
    for r in rows:
        by_team[r.team_abbr][r.game_id].append(r)
        by_player[r.player_id].append(r)
    leader_prev = {}
    for team, gs in by_team.items():
        order = sorted(gs, key=lambda gid: games[gid].game_date)
        for prev, cur in zip(order, order[1:]):
            lead = max(gs[prev], key=lambda r: r.pass_attempts or 0)
            leader_prev[(team, cur)] = lead.player_id
    out = []
    for pid, rs in by_player.items():
        rs.sort(key=lambda r: games[r.game_id].game_date)
        for i, r in enumerate(rs):
            g = games[r.game_id]
            if (g.season or 0) < FIRST_SEASON or leader_prev.get((r.team_abbr, r.game_id)) != pid:
                continue
            prior = rs[max(0, i - 10):i]
            if len(prior) < 3 or 2 * sum(1 for p in prior if (p.pass_attempts or 0) >= BAR) >= len(prior):
                continue
            opp = g.away_team_abbr if g.home_team_abbr == r.team_abbr else g.home_team_abbr
            if team_id.get(opp) is None:
                continue
            out.append((r, g, team_id[opp]))
    return out


def collect(db, samples, project=None):
    from football.projection_engine import DEFAULT_CONFIG, project_nfl_player_stat
    project = project or project_nfl_player_stat
    on_cfg = replace(DEFAULT_CONFIG, qb_starter_lookback=True)
    out, changed = defaultdict(list), 0
    for r, g, opp in samples:
        home = g.home_team_abbr == r.team_abbr
        for market, col in MARKETS:
            r0 = project(db, r.player_id, opp, col, home, as_of=g.game_date, config=DEFAULT_CONFIG)
            r1 = project(db, r.player_id, opp, col, home, as_of=g.game_date, config=on_cfg)
            if not r0 or not r1:
                continue
            if market == PRIMARY and r1.get("qb_lookback"):
                changed += 1
            out[market].append({"cluster": (r.team_abbr, g.id), "phase": "all", "actual": float(getattr(r, col) or 0),
                                "off": (r0["projected"], r0["sd"]), "on": (r1["projected"], r1["sd"])})
    return out, changed


def report(results, n_slice, changed) -> str:
    from analysis import nfl_tiered_test as tt
    f = lambda v, d=2: "-" if v is None else f"{v:.{d}f}"  # noqa: E731
    L = ["## QB role change - starter lookback (docs/ABSENCE-ANALYSIS-PLAN.md)",
         f"Slice: {n_slice} QB player-games (2023 on). The lookback changed the window in {changed} of them.", "",
         "| market | rows | MAE off -> lookback | improvement | 95% CI | smallest detectable | bias off -> lookback | "
         "calErr off -> lookback | decision |", "|---|---|---|---|---|---|---|---|---|"]
    for m, _ in MARKETS:
        r = results.get(m) or {}
        if not r.get("n"):
            L.append(f"| {m} | 0 | | | | | | | |")
            continue
        primary = m == PRIMARY
        verdict = tt.decide(r) if primary else "(secondary)"
        if primary and r.get("mde") is not None and r["mde"] > MDE_LIMIT:
            verdict += f"; underpowered (MDE {r['mde']:.1f} > {MDE_LIMIT:.0f})"
        L.append(f"| {m}{' (primary)' if primary else ''} | {r['n']} | {f(r['mae_off'])} -> {f(r['mae_on'])} | "
                 f"{f(r['gain'], 3)} | [{f(r['lo95'], 3)}, {f(r['hi95'], 3)}] | {f(r.get('mde'))} | "
                 f"{f(r['bias_off'])} -> {f(r['bias_on'])} | {f(r['cal_off'])} -> {f(r['cal_on'])} | {verdict} |")
    return "\n".join(L) + "\n"


def main():
    from analysis import nfl_tiered_test as tt
    from database.db_updater import SessionLocal
    db = SessionLocal()
    try:
        samples = slice_rows(db)
        rows, changed = collect(db, samples)
    finally:
        db.close()
    text = report({m: tt.evaluate(rows.get(m, [])) for m, _ in MARKETS}, len(samples), changed)
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
