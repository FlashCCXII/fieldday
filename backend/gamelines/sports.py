"""
Per-league settings for league-generic game lines: which markets exist, how
results are distributed, how ties are handled, and the rating model's knobs.

  family   "normal"  margin/total ~ Normal (football, baseball runs)
           "poisson" each team's score ~ Poisson (hockey, soccer goals) -
                     draws, puck/run lines and BTTS fall out of the joint
                     distribution instead of being bolted on
  ties     "none"    can't end level (CFB has OT)
           "ot"      level after regulation goes to OT/shootout - the
                     moneyline is "wins the game", a regulation tie split
                     50/50 (NHL; MLB plays extra innings)
           "draw"    a draw is a result: the moneyline is "wins in 90",
                     and DRAW is its own market (soccer)
  pool     leagues whose games are rated TOGETHER (soccer: a club's league
           and Champions League games are the same team); keyed on the
           source's team id, which is shared across competitions

The SDs for "normal" leagues are measured where closing lines exist
(analysis/backtest_game_lines.py); MLB's are initial values, flagged.
"""
SOCCER_POOL = ("epl", "laliga", "bundesliga", "seriea", "ligue1", "ucl", "worldcup", "euro")

BASE_MARKETS = ("SPREAD", "COMBINED_SCORE", "MONEYLINE", "TEAM_POINTS")

CONFIG = {
    "cfb": dict(family="normal", ties="none", markets=BASE_MARKETS,
                margin_cap=28.0, ridge=3.0, prior_weight=0.35, pool=("cfb",)),
    "nhl": dict(family="poisson", ties="ot", markets=BASE_MARKETS,
                margin_cap=5.0, ridge=3.0, prior_weight=0.35, pool=("nhl",)),
    # Normal for runs: overdispersed for a Poisson. SDs are starting values
    # (MLB run-line results around ~8.9-run totals) until measured.
    "mlb": dict(family="normal", ties="ot", markets=BASE_MARKETS, sds=(4.4, 4.6, 3.1),
                margin_cap=10.0, ridge=3.0, prior_weight=0.35, pool=("mlb",)),
    # Basketball: normal margins. SDs are starting values (WNBA margins ~12,
    # totals ~160) until measured with analysis/backtest_game_lines.py.
    "wnba": dict(family="normal", ties="ot", markets=BASE_MARKETS, sds=(12.0, 15.0, 9.5),
                 margin_cap=25.0, ridge=3.0, prior_weight=0.35, pool=("wnba",)),
    **{lg: dict(family="poisson", ties="draw",
                markets=("MONEYLINE", "DRAW", "SPREAD", "COMBINED_SCORE", "TEAM_POINTS", "BTTS"),
                margin_cap=4.0, ridge=3.0, prior_weight=0.5, pool=SOCCER_POOL)
       for lg in SOCCER_POOL},
}


def config(league: str) -> dict:
    return CONFIG.get(league, CONFIG["cfb"])


def markets(league: str):
    return config(league)["markets"]
