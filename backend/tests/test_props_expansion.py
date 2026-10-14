"""
More MLB and NHL props, and the NFL fantasy score in PrizePicks' format.

Box-score and play-by-play shapes were checked live (13 Oct 2026): MLB
pitching lines carry pitchesThrown / strikes / balls / wins; batting lines
carry hitByPitch but NOT pitches seen. NHL box scores have no faceoffs-won
count or power-play points - those come from the play-by-play.
"""
import os
import sys
import types

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from football.projection_engine import NFL_COMPOSITE_STATS, nfl_props_for_position  # noqa: E402
from gamelines import mlb_source, nhl_source, props  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


def close(name, got, want, tol=1e-6):
    (PASS if got is not None and abs(got - want) <= tol else FAIL).append((name, got, want))


# --- MLB ------------------------------------------------------------------------------------
bat = {"stats": {"batting": {"plateAppearances": 5, "atBats": 4, "hits": 3, "doubles": 1, "triples": 0, "homeRuns": 1,
                             "runs": 2, "rbi": 3, "baseOnBalls": 1, "hitByPitch": 0, "stolenBases": 1, "strikeOuts": 1,
                             "totalBases": 7}}}
line, usage, _ = mlb_source.player_line(bat)
# PrizePicks: 1B 3, 2B 5, HR 10, R 2x2, RBI 2x3, BB 2, SB 5 = 3+5+10+4+6+2+5 = 35
close("hitter fantasy score (PrizePicks scoring)", props.value(props.market("mlb", "HITTER_FANTASY"), line), 35.0)
close("singles = hits minus extra-base hits", props.value(props.market("mlb", "SINGLES"), line), 1.0)
close("plate appearances", props.value(props.market("mlb", "PLATE_APPEARANCES"), line), 5.0)

ace = {"stats": {"pitching": {"battersFaced": 25, "gamesStarted": 1, "outs": 21, "earnedRuns": 2, "strikeOuts": 9,
                              "hits": 4, "baseOnBalls": 1, "pitchesThrown": 98, "strikes": 66, "balls": 32, "wins": 1}}}
pl, _, starter = mlb_source.player_line(ace)
check("quality start recorded, starter flagged", (pl["p_qualityStart"], starter), (1, True))
# W 6 + QS 4 - ER 2x3 + K 9x3 + outs 21 = 6+4-6+27+21 = 52
close("pitcher fantasy score (PrizePicks scoring)", props.value(props.market("mlb", "PITCHER_FANTASY"), pl), 52.0)
check("pitch counts kept", (props.value(props.market("mlb", "PITCHES_THROWN"), pl),
                            props.value(props.market("mlb", "PITCHER_STRIKES"), pl),
                            props.value(props.market("mlb", "PITCHER_BALLS"), pl),
                            props.value(props.market("mlb", "BATTERS_FACED"), pl)), (98.0, 66.0, 32.0, 25.0))
short = {"stats": {"pitching": {"battersFaced": 20, "gamesStarted": 1, "outs": 15, "earnedRuns": 1}}}
check("5 innings isn't a quality start", mlb_source.player_line(short)[0]["p_qualityStart"], 0)
check("lines carry the stat format version", (line["_v"], pl["_v"]), (2, 2))

check("defaults vs '+ Add stat' (batter)",
      ("HITTER_FANTASY" in props.markets_for("mlb", "CF"), "SINGLES" in props.markets_for("mlb", "CF"),
       "SINGLES" in props.markets_for("mlb", "CF", include_extra=True)), (True, False, True))

# --- NHL ------------------------------------------------------------------------------------
pbp = {"homeTeam": {"id": 6}, "awayTeam": {"id": 4}, "plays": [
    {"typeDescKey": "faceoff", "details": {"winningPlayerId": 11}},
    {"typeDescKey": "faceoff", "details": {"winningPlayerId": 11}},
    {"typeDescKey": "faceoff", "details": {"winningPlayerId": 22}},
    # home power play (away 4 skaters, home 5): scorer + both assisters get a PPP
    {"typeDescKey": "goal", "situationCode": "1451",
     "details": {"eventOwnerTeamId": 6, "scoringPlayerId": 11, "assist1PlayerId": 12, "assist2PlayerId": 13}},
    # 5-on-5: nobody gets a PPP
    {"typeDescKey": "goal", "situationCode": "1551", "details": {"eventOwnerTeamId": 6, "scoringPlayerId": 12}},
    # away pulled its goalie (6 skaters, own goalie 0): an empty-net extra attacker isn't a PP
    {"typeDescKey": "goal", "situationCode": "0651", "details": {"eventOwnerTeamId": 4, "scoringPlayerId": 30}},
]}
c = nhl_source.pbp_counts(pbp)
check("faceoffs won from the play-by-play", (c[11]["faceoffsWon"], c[22]["faceoffsWon"]), (2, 1))
check("power-play points: goal + assists on the PP only",
      (c[11]["powerPlayPoints"], c[12]["powerPlayPoints"], c[13]["powerPlayPoints"], c.get(30, {}).get("powerPlayPoints", 0)),
      (1, 1, 1, 0))
sk = nhl_source.skater_stats({"goals": 1, "assists": 0, "points": 1, "sog": 3, "toi": "18:30"}, c[11])
check("skater line: minutes, faceoffs, PPP", (sk["toiMin"], sk["faceoffsWon"], sk["powerPlayPoints"]), (18.5, 2, 1))

# Continuous markets use a normal curve with the player's own spread.
p_toi = props.over_prob(props.market("nhl", "TIME_ON_ICE"), 18.5, 3.0 ** 2, 17.5)
check("time on ice: 1 min below an 18.5 mean with sd 3 is ~63% over", round(p_toi, 2), 0.63)

# --- NFL fantasy score ------------------------------------------------------------------------
# Jaxon Smith-Njigba's case: the gap to PrizePicks was the reception scoring.
jsn = {"receptions": 5, "receiving_yards": 83, "receiving_tds": 1}
score = lambda key: sum(w * jsn.get(c, 0) for c, w in NFL_COMPOSITE_STATS[key].items())  # noqa: E731
close("½ PPR", score("FANTASY_HALF_PPR"), 16.8)
close("PrizePicks Fantasy Score: full PPR", score("FANTASY_SCORE"), 19.3)
close("the difference is 0.5 per catch", score("FANTASY_SCORE") - score("FANTASY_HALF_PPR"), 2.5)
check("receivers see the PrizePicks score by default",
      ("FANTASY_SCORE" in nfl_props_for_position("WR"), "FANTASY_HALF_PPR" in nfl_props_for_position("WR")), (True, False))

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
