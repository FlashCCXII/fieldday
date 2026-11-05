# Teammates-out analysis plan (item 27b/27f), fixed 4 Nov 2026

Written **before** the next run, after the first two runs and a review of
them. Anything run that is not on this page is exploratory and cannot ship.

## What the first runs did and did not show (corrections)

- NFL, 3 Nov: "the fit didn't beat no change" was about 940 held-out
  player-games at the target level (ΔMAE +0.005). The ~50 was the
  projection-level backtest. No confidence interval or minimum detectable
  effect was reported, so **"no effect" was never shown**. The test may have
  been too weak to see one.
- The held-out bootstrap resampled player rows, not games. Players in the same
  game are not independent, so the P-values were overstated. That includes the
  NBA "P(better) = 1.00" on minutes.
- The fit measured absolute targets against each player's own prior average,
  not shares. But the "everyone" term spread the vacated targets in proportion
  to shares, and the live "learned" mode used shares, so share and volume
  were mixed.
- The negative "everyone" coefficient (train CI −0.26 to −0.14) is a real
  association in the training seasons. **Why** it is negative was not tested.
  "The team throws less" was a story, not a result.
- Targets that went to players with no history in the window were invisible:
  those players had no baseline row.
- Absences were pooled across all tiers (depth players included) and across
  game 1 vs later games of an absence, when the baseline already contains the
  absence.

## Fixed plan for the next NFL run (`analysis/nfl_absence_study.py`)

**Unit.** Targets per game, the intermediate quantity. Yards come later and
only if targets pass.

**Absentee tiers** (from the team's prior games that season, before the game):
WR1, WR2 by WR target share; TE1 by TE target share; RB1 by carry share;
QB1 by pass attempts (QB is a volume/regime check only, not a share
redistribution).

**Absence-game number.** 1 = the first game of the absence; 2+ = later games,
which the recent-form baseline already contains.

**Recipient roles.** WR1, WR2, WR3, TE1, RB1, other (by prior target share).

**Diagnostics, reported every run:**
1. Event counts by tier × absence-game number (1, 2, 3+).
2. Power: for each slice, cluster count, SE of the improvement, and the
   minimum detectable effect (2.8 × SE: 80% power, one-sided α = 0.025).
3. Team volume: team pass attempts and team targets on tier-out dummies,
   controlling for spread, total, home, the opponent's prior passing yards
   allowed, the team's prior pace, and a QB change. Team-season fixed effects,
   cluster bootstrap by game.
4. Neutral-script pass rate (1st and 2nd down, win probability 0.2 to 0.8,
   nflverse play-by-play) on the same dummies. If attempts fall but the
   neutral rate doesn't, the cause is game script.
5. Replacement accounting: the share of team targets going to players with no
   appearance in the window, absence games vs. other games.

**Variants (exactly two, against V0 = player's own prior average):**
- V1 share: (baseline share + Δshare[tier, role, game 1 vs 2+]) × the
  team's baseline volume.
- V2 two-part: (baseline share + Δshare) × (team baseline volume +
  Δvolume[tier, game 1 vs 2+]).

Each Δ is partially pooled toward zero: mean × n / (n + 30), with n the
number of training events.

**Evaluation.** Walk-forward: every season from the third on is scored with
only earlier seasons for fitting. Pooled over the scored seasons.

**Metric.** Mean Poisson deviance of targets (primary). MAE is secondary.

**Primary slice.** Recipients in team-games where WR1, WR2, TE1 or RB1 is out
for the first game of the absence. The 2+ slice is secondary.

**Bootstrap.** 2,000 resamples of team-games (clusters).

**Decision rule.** A variant may ship (for the primary slice) only if the
97.5% one-sided lower bound of its mean deviance improvement over V0 is
above 0. That is Bonferroni over the two variants. Otherwise it stays off.
If the minimum detectable effect is larger than ~0.5 targets per game, the
run is recorded as **underpowered**, not as "no effect".

**Not covered by this test.** It uses who actually missed the game (box
scores). Live, only the pre-game report is known (Questionable, late
scratches). A pass here is best case. Calibration at the posted line is
checked only after a pass.

## NBA (separate, not inferred from NFL)

The one pre-registered NBA variant is "new absences only" (a teammate who
played 2 of the last 3 games and is out now), at ×0.5 and ×1.0 vs off. The
slice is the games where that happens, in the projection backtest. Same
decision rule: ship only if the cluster-bootstrap lower bound of the
improvement is above 0. The fit report now uses team-game clusters and
prints the improvement's 95% CI and the minimum detectable effect.

## Other sports

NHL goalies and lineups, MLB lineups, WNBA: each gets its own plan before
any run. Nothing above carries over.
