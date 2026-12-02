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

## Results, run of 4 Nov 2026 (recorded before any change)

**NFL study (`nfl_absence_study.py`).**
- **Events:** 139–199 first-game absences per tier. That's enough events.
- **Team volume:** WR1 out cuts pass attempts by 0.9 (95% CI −1.7 to 0.0) and team
  targets by 0.9. TE1 out cuts attempts by 1.3 (CI −2.1 to −0.4). RB1 out and QB change
  show no effect.
- **Neutral-script pass rate:** WR1 out is −1.9 points (CI −3.3 to −0.4), so the WR1
  drop is not only game script; teams pass less in neutral situations. For TE1 the
  CI includes 0, so script and approach can't be separated.
- **Replacements:** in game 1 of a top-tier absence, players with no history take
  4.6% of team targets vs 1.6% normally (+3.0 points, CI 2.3 to 3.7). That's about one
  target a game that the incumbents never see.
- **Variants (primary, game 1, 349 team-games, MDE 0.03 targets):**
  - V1 deviance +0.306 (lower bound +0.232). V2 +0.298 (lower bound +0.230).
    **Both pass the rule.**
  - MAE moved the other way: 1.760 → 1.779 (V1) and 1.767 (V2). Both changes are
    inside the MDE. Deviance rewards getting the mean right, including the backups
    whose targets jump; MAE rewards the median. Not a contradiction, but noted.
  - Secondary (game 2+): both improve deviance (lower bounds > 0). MAE is again
    slightly worse.
- **Pooled position-only fit (`absence_fit.py`, no tiers):** no improvement, CI
  −0.023 to 0.012, MDE 0.024. This test was powered, so the untiered model has no
  useful effect. Tiering is what found the signal (point 6 of the review).

**NBA.**
- **Minutes fit:** improves held-out minutes for all absences (0.258, CI 0.13 to 0.43)
  and for new absences (0.240, CI 0.09 to 0.42).
- **Projection backtest on new-absence games (~706):**
  - PTS ×0.5: +0.026 (worse, noise). ×1.0: +0.068 (worse). Bias 0.01 → 0.39 / 0.78.
  - REB: noise.
  - AST: worse.
  - The harness's paired bootstrap resamples rows, so its P-values are optimistic.
    Its point estimates are not better either way.
- **Verdict: fails, stays off.** Minutes do rise, but the stats don't rise with them.
  The likely cause is the rate side: per-minute production falls for the players
  absorbing the minutes. That's a hypothesis for phase 2, not a result.

## Phase 2 plan (fixed 4 Nov 2026, before any phase-2 run)

**NFL A: projection-level test of V2 (the two-part model that passed).**
- Implement V2 in the engine as redistribution mode "tiered": share deltas by
  (tier, role, game 1 vs 2+) and volume deltas by (tier, game 1 vs 2+), fitted by
  the study on all seasons before the scored one.
- Absences from **pre-game designations** (Out = 1, Doubtful = 0.75), not box
  scores. This is the real-time case.
- **Markets:** receptions is primary. Receiving yards and targets are secondary.
- **Slice:** player-games with a WR1/WR2/TE1/RB1 teammate out, game 1 vs 2+ reported
  separately.
- **Rule:** ship if the team-game cluster-bootstrap 97.5% lower bound of the
  receptions MAE improvement is above 0, AND calibration error on that slice
  isn't worse by more than 1 point. Otherwise it stays off.
- **One configuration:** V2 at full weight. No weight sweep.

**NFL B: player types and team layer (the Lamar/Brissett question).** Only after A.
- Add a carries pool. Describe the absentee by role and profile: QB rushing
  share, WR target depth.
- Describe the replacement by profile.
- Add a team-specific adjustment shrunk by games observed: weight n/(n + 8)
  team-games without the player.
- Same rule as A.

**NBA C: rate side.**
- Points, rebounds and assists per minute for players absorbing new minutes, vs
  their own baseline rate.
- If the rate falls, test "minutes × fitted rate" with the same rule as A on PTS.
- The projection harness must cluster by team-game first.

## Phase 2 test A, run of 5 Nov 2026 (recorded as-is)

- **Receptions (primary):** MAE 1.440 → 1.404, improvement 0.036, 95% CI
  [−0.015, 0.091]. **Fails the rule.** It stays off.
- Every market moved the same way. Bias went toward 0: receptions −0.70 → −0.51,
  yards −7.8 → −5.6, targets −1.1 → −0.8. Calibration error dropped 10.4 → 7.3
  (receptions). Targets' own lower bound was just above 0 (secondary).
- The off model under-projects these players badly on this slice. Calibration
  error is 10–14 here vs ~4 overall.
- **The run was far too small:** 101 player-games in 33 team-games. The harness
  drew a random 12,000 player-games across all positions and seasons, and only
  ~1% landed in the slice. The CI is ~0.1 receptions wide, wider than the effect.
  This is a design flaw in the harness, not evidence of no effect.

**Committed before re-running (4 Nov rule unchanged):** one re-run of test A on
the **complete** slice.
- Every pass catcher in every team-game of a scored season (2023–2026) where a
  WR1/WR2/TE1/RB1 is designated Out/Doubtful before the game.
- Same single configuration, same markets, same rule.
- It also reports what share of box-score absences had a pre-game designation
  (coverage), and the smallest effect it can detect.
- **That run is final for A.** Pass or fail, there is no further re-run of A.
  It contains the 101 rows above, a small optional-stopping bias that the full
  sample (expected 10×+ larger) dilutes.

## Phase 2 test A, final run, 5 Nov 2026: CLOSED as failed

- **Receptions:** MAE 1.388 → 1.394, improvement −0.007, 95% CI [−0.034, 0.019],
  MDE 0.037. **Fails.** Per the pre-commitment this is final for A, so the tiered
  model stays off.
- Bias moved toward 0 in every market and calibration error dropped (4.31 → 2.58
  on receptions), but MAE was the rule and it did not move.
- **Coverage: 35 of 692 (5%) team-games with a real tier absence had a usable
  pre-game designation.** The test measured 5% of the slice it was meant to.
- **Root cause, found after the fact (a data issue, not a model result):**
  `data_seeder._injury_as_of_safe` takes ONE kickoff per (season, week), the
  first game's date at midnight UTC (usually Thursday), and requires
  `date_modified` to be before it. Game designations (Out/Doubtful) come on the
  Friday report for Sunday games, so they're almost always marked unsafe. Every
  NFL backtest that reads injuries with `as_of_safe` has seen ~5% of the real
  designations. The live app does not use the flag, so live is unaffected.

**Decisions (made before any further run):**
1. A stays closed. A historical re-test after fixing the flag would be the third
   look at the same seasons and would be **exploratory only**. It cannot ship
   the model.
2. **The flag gets fixed regardless:** a per-team kickoff (date and time) per
   game. Every other NFL backtest depends on it.
3. Any decision to ship the tiered NFL model comes from a **prospective shadow
   test** (below), on games that haven't been played yet.

## Prospective shadow test (pre-registered 5 Nov 2026)

- **From deploy on:** for every NFL player-game in the slice (a WR1/WR2/TE1/RB1
  teammate Out/Doubtful on the live pre-game report, from the injury archive),
  store BOTH projections at kickoff: off and tiered. Users only ever see "off".
  The coefficients are frozen at "latest" as of deploy.
- **Same markets, primary metric and rule as test A:** receptions MAE, the
  team-game cluster bootstrap lower bound > 0, and calibration not worse by
  > 1 point.
- **Judged once:** at the end of the 2026 regular season, or at 120 slice
  team-games, whichever is LATER. If the MDE then is above 0.04 receptions, it is
  reported as underpowered and continues into 2027 (next judgement at 240).
- **NFL phase B** (player types, team layer) waits on this.
- **NBA phase C** (rate side) is independent and can proceed.

**How it's built (fixed 5 Nov 2026, before any shadow data exists):**
- **Freeze:** the first NFL snapshot run after deploy fits the tiered model on
  every game played so far and stores it (`frozen:nfl_tiered`, with the time
  it was frozen and the last game date it saw). It is never refitted. Only
  games that kick off after that time are scored.
- **Both projections from one engine call each:** the shadow stores "off" and
  "tiered" from `project_nfl_player_stat`, identical except the tiered step,
  with their sds. The projection users see is unchanged. Test A's row format,
  trimming, metric, bootstrap and rule are reused as-is.
- **Which snapshot:** the last live snapshot before kickoff per player, game
  and market. A player is in the slice only if that last snapshot carries a
  shadow (so a WR1 upgraded to active before kickoff takes his teammates out).
  DNPs and unsettled games are excluded.
- **Blind until due:** `nfl_shadow_report.py` (Model checks → nfl-shadow) shows
  counts and the smallest detectable effect only, never the errors.
  `--judge` (nfl-shadow-judge) refuses until the end of the 2026 regular
  season AND 120 slice team-games (counted on receptions), whichever is later,
  plus 2 days to settle. Stage 1 uses only team-games up to that point.
- **Underpowered at stage 1** (MDE > 0.04): only the MDE is printed, nothing
  else, and the test runs on to the 240th team-game. Stage 2 reports whatever
  it finds, noting if it's still underpowered.

## NBA phase C: per-minute rates (pre-registered 5 Nov 2026, before any run)

**Question.** When a rotation player is newly out, do the teammates who pick up
his minutes produce at their usual per-minute rate? The minutes fit passed
but the projections failed with bias moving up, so the stat didn't follow the
minutes. This study finds out whether the rate is why. It's a diagnostic: it
can't ship anything by itself.

**Data.** Regular-season box scores (season_type 2 or missing), every season on
file. Each team-game is compared with the team's previous 10 games in the same
season (at least 5 needed).

**Team-games.**
- *Absence:* a rotation player (at least 3 of the last 10 games, averaging 12+
  minutes) who played 2 of the last 3 games has no minutes in this one. That's
  the same definition the minutes fit and the engine use.
- *Control:* no rotation player missing at all.
- Team-games with only longer absences are left out.

**Players scored.** Everyone who plays in the game and has a baseline: at least
5 of the team's last 10 games, averaging 10+ minutes. Baseline rate =
stat ÷ minutes over those games. Expected = baseline rate × his minutes in this
game. Minutes change Δm = his minutes − his baseline minutes.

**Bins of Δm:** below −4, −4 to +4, +4 to +8, above +8. "Absorbers" are Δm ≥ +4.

**Estimates, per stat (PTS primary; REB, AST secondary; FGA as the mechanism):**
1. **R (absorbers, absence games):** Σ actual ÷ Σ expected, as log R. Below 0
   means they produce less per minute than usual.
2. **D (absorbers):** absence minus control at the same Δm bin, Σ over the
   absorber bins weighted by absence player-games:
   Σ w_b × (log R_absence,b − log R_control,b). Below 0 means the drop is
   specific to absences, not just extra minutes.
3. Both again for all bins (secondary), plus mean Δm per set.

**Uncertainty.** 2,000 resamples of team-games (clusters), absence and control
resampled separately. 95% intervals. MDE = 2.8 × SE. Any MDE above 0.05 (about
5%) is reported as **underpowered** for that estimate.

**What each outcome leads to (fixed now):**
- PTS R upper bound < 0 AND D upper bound < 0: the drop is absence-specific.
  Next: "minutes × fitted rate" with an absence rate term by Δm bin, tested on
  the projection harness with team-game clustering, same rule as A, on PTS.
- PTS R upper bound < 0, D's interval includes 0: extra minutes come at a lower
  rate in general. Next: same test, but with a general rate-vs-minutes curve
  fitted on all games and no absence term.
- PTS R's interval includes 0 and it's powered: the rate isn't the cause. The
  failure is in how the minutes gain reaches the projection. NBA absence work
  stops until a new plan is written.
- Underpowered: recorded as such, not as "no effect".

**Known limits.** Realized minutes are an outcome, so absorbers are partly
selected on how the game went (blowouts, a hot night). That's why D compares
like with like on Δm, and why nothing ships without the projection-level test.
A player traded away also looks "newly out". His minutes still go to
teammates, so he stays in.

## NBA phase C, run of 5 Nov 2026 (recorded as-is)

Run offline on the stats snapshot exported 2026-11-05 22:24 UTC, seed 0.
6,075 team-games with a new absence and 1,336 control. 49,428 and 12,617
player-games scored. Mean minutes change: absence +0.81, control −1.62.

| stat | R absorbers | D absorbers | R everyone | D everyone |
|---|---|---|---|---|
| PTS (primary) | +6.6% [+6.0, +7.4] | +2.0% [+0.0, +4.1] | +1.1% [+0.8, +1.5] | +0.8% [−0.1, +1.6] |
| REB | +0.7% [−0.1, +1.4] | −2.0% [−4.1, +0.4] | −0.3% [−0.7, +0.2] | −0.5% [−1.5, +0.5] |
| AST | +2.5% [+1.5, +3.5] | +5.8% [+2.4, +9.4] | +1.6% [+1.0, +2.2] | +1.9% [+0.4, +3.3] |
| FGA | +2.5% [+2.0, +3.0] | +4.0% [+2.4, +5.4] | +1.2% [+0.9, +1.5] | +2.6% [+2.0, +3.3] |

(95% CIs, converted from log ratios. Every MDE is under 0.05, so all are powered.)

**Reading, by the rule fixed before the run:** the PTS rate RISES for absorbers
(lower bound +6.0%). The rate isn't why the boosted projections ran high.
**NBA absence work stops until a new plan is written.**

Notes, not results:
- The rate climbs with the minutes change in control games too (PTS 0.92 below
  −4 minutes, 1.07 above +8). That's the selection named under "Known limits":
  players who are playing well get more minutes. R by itself mostly measures
  that. D is the like-for-like part.
- D says absorbers take more shots (FGA +4.0%) and make more assists (+5.8%) per
  minute than normal games at the same minutes change. Usage goes up, not down.
- So the over-projection most likely comes from the minutes side reaching the
  projection: who the boost gave minutes to vs who actually got them, or
  double counting with the engine's recent-form weighting. That's a lead for
  the new plan, not a finding.

## NBA phase D: where the boost's extra points go (pre-registered 5 Nov 2026, before any run)

Written after phase C and before looking at any new data. Nothing has been
run for D.

**What's known.**
- The minutes fit improved held-out minutes (new absences: 0.24, CI 0.09 to 0.42).
- The boost then made PTS projections worse, with bias up from 0.01 to 0.39
  (×0.5) and 0.78 (×1.0).
- Phase C says per-minute production doesn't fall.
- So the extra points the boost adds don't show up, and the minutes side is the
  suspect.

**How the engine and the boost fit together (from the code):**
- The engine projects minutes as a recency-weighted mean of the player's own
  recent games, with his lowest game dropped. It multiplies that by a
  per-minute rate, then applies the opponent, location and defence steps.
- The boost computes f = (base + gain) ÷ base. Here, base is a plain mean of
  his minutes over the team's last 10 games, which is a different reference.
  It then multiplies the whole projection by f.

**Hypotheses (one run tests all three; none is assumed):**
- H1, reference mismatch: the gain is sized against the plain mean but lands
  on the engine's minutes.
- H2, the baseline already contains absences: in phase C, 6,075 team-games
  had a new absence and only 1,336 had a full roster. Full-roster games ran
  1.6 minutes below the window. Recent games already carry a typical amount of
  absence, so a boost with no matching cut is one-sided.
- H3, wrong recipients: the predicted gain isn't on the players who actually
  get the minutes.

**Data.**
- Regular-season games from 2023-24 to the snapshot date. Team-games and
  scored players are defined exactly as in phase C (new absence vs full
  roster).
- The engine runs at its live settings (off), as of the game date. Absences
  come from box scores (best case).
- **Coefficients, walk-forward:** the committed coefficients file has no NBA
  set, so the boost is the identity today. For each scored season, the
  new-absence minutes model (`absence_fit.fit` on fresh-only rows) is fitted
  on earlier seasons only. 2023-24 uses 2022-23. No scored game ever informs
  its own f.
- f is the boost's raw factor at ×1.0. P0 = off projection, P1 = P0 × f,
  Mproj = engine minutes, base = the boost's base. Y = actual stat,
  Ma = actual minutes.
- **Runtime rule (decided now):** if the full run takes over 30 minutes on
  the snapshot, it uses a random half of team-games (seed 0), and says so in
  the output.

**Measures (PTS primary; REB, AST secondary):**
1. **Pass-through β:** fit Y − P0 = a + β × (P1 − P0) on new-absence
   player-games. β is the share of the boost's added points that actually show
   up. 1 = right size, 0 = none.
2. **Minutes pass-through β_min:** fit Ma − Mproj = a + β_min × Mproj × (f − 1)
   (tests H3, and H1 through the reference).
3. **Bias by roster state:** mean Y − P0 and mean Ma − Mproj in absence vs
   full-roster games, and their difference (tests H2).
4. **Reference check:** mean Mproj ÷ base in absence games (tests H1).
   Descriptive only.

**Uncertainty.** 2,000 resamples of team-games, with absence and control
resampled separately for measure 3. 95% CIs. MDE = 2.8 × SE. The power bar is
an MDE of at most 0.3 for β and β_min, and at most 0.15 PTS (0.5 minutes) for
measure 3.

**What each outcome leads to (fixed now):**
- **PTS β lower bound > 0:** the boost carries a real signal at the wrong size.
  The candidate is "calibrated": the engine's w_absence = β (the linear form is
  exactly the engine's 1 + w × (f − 1)), fitted on all data up to the freeze.
  It goes to the NBA shadow test (phase D2). Nothing ships from D itself.
- **PTS β interval includes 0, powered:** the off engine already reflects new
  absences on average, so the boost is closed. If measure 3 shows full-roster
  games over-projected (upper bound < 0 on both PTS and minutes), that's the
  lead for a separate "full roster" plan, not built here.
- **PTS β upper bound < 0:** the boost points the wrong way. Closed, as above.
- **Underpowered:** recorded as such.

## NBA phase D2: prospective shadow test (pre-registered now; used only if D says "calibrated")

- **Freeze:** w = β from D. Users see only the live (off) projection.
- **Live slice:** NBA projection snapshots in the slice store off and
  calibrated PTS, REB and AST. The slice is player-games where a rotation
  teammate is newly Out or Doubtful on the live feed (the engine's
  fresh_only definition).
- **Rule as in A:** the PTS MAE improvement's 97.5% lower bound (team-game
  cluster bootstrap) is above 0, and calibration isn't worse by more than
  1 point.
- **Judged once** at 150 slice team-games, about 3 weeks of games. If the MDE
  is then above 0.10 PTS, it's underpowered: only that is shown, and the test
  continues to 300, where it's final.
- **Blind** like the NFL test: status shows counts and power only, and the
  data copy strips the calibrated numbers.

## NBA phase D, run of 5 Nov 2026 (recorded as-is)

Snapshot exported 2026-11-05 22:24 UTC. Every team-game: the probe measured
0.007 s per player-game, so the full run took about 6 minutes and no half
sample was needed. Seeds 0.
- 37,019 player-games in 4,552 new-absence team-games, and 9,856 in 1,047
  full-roster team-games.
- Walk-forward coefficients per season: alpha_same 0.061 to 0.077,
  alpha_other 0.320 to 0.283.
- Every absence player-game had f > 1. Mean f 1.060.

**Pass-through** (1 = the boost's extra shows up in full):

| measure | estimate | 95% CI | MDE |
|---|---|---|---|
| β PTS (primary) | 0.950 | [0.811, 1.091] | 0.200 |
| β REB | 0.567 | [0.411, 0.708] | 0.213 |
| β AST | 0.701 | [0.523, 0.886] | 0.263 |
| β_min (minutes) | 0.777 | [0.697, 0.859] | 0.114 |

**Actual minus off projection** (95% CIs):

| | new-absence games | full roster | difference (MDE) |
|---|---|---|---|
| PTS | +0.583 [+0.521, +0.643] | −0.836 [−0.932, −0.744] | +1.419 [+1.301, +1.527] (0.159) |
| REB | +0.163 [+0.136, +0.190] | −0.286 [−0.331, −0.242] | +0.449 (0.074) |
| AST | +0.150 [+0.130, +0.170] | −0.141 [−0.171, −0.109] | +0.291 (0.054) |
| Minutes | +0.222 [+0.139, +0.303] | −2.282 [−2.398, −2.168] | +2.504 (0.206) |

**Reference check:** engine minutes ÷ boost base = 1.030.

**Reading, by the rule fixed before the run:** the PTS β lower bound is
+0.81 > 0, which means **"calibrated"**. The boost carries a real signal, close
to full size on points. w_absence = 0.95 goes to the D2 shadow test. Nothing
ships from D.

Notes, not results:
- **This contradicts the 3–4 Nov projection backtest, and the likely reason is
  how that backtest picked games.** `backtest.collect_samples` takes the NEWEST
  N player-games, and the NBA run used 1,500. That's the first two weeks of
  2026-27. There, the boost's team window (`basketball/absence.team_games`, the
  last 10 team games with no season filter) reaches back into April 2026, so a
  player who left in the summer "played 2 of the last 3" and looks newly out in
  a box-score backtest. That sample also kept only player-games with 10+ actual
  minutes, which is a filter on the outcome.
- Live is protected from the first part: it reads Out/Doubtful from the injury
  feed, so departed players are never flagged. The window still mixes seasons
  for a team's first 10 games. That's a fix to consider in its own right.
- **H2 holds:** full-roster games are over-projected by 0.84 PTS and 2.3
  minutes, and new-absence games are under-projected by 0.58 PTS. The engine's
  recent games contain a typical amount of absence. A symmetric version (a cut
  for full rosters, as well as the boost) is a lead for a separate plan.
- **H3, partly:** 78% of the boost's minutes show up. Points reach 95% because
  per-minute scoring rises (phase C). Rebounds and assists reach 57% and 70%.
- **H1 is small:** the boost's gain lands on engine minutes 3% higher than its base.

## NBA phase D2: decisions and build (fixed 5 Nov 2026, before any shadow data)

- **Weights, one per stat:** PTS 0.950, REB 0.567, AST 0.701, the phase D
  pass-through for each. The D2 plan said "w = β", and β differs by stat.
  Daniel chose per-stat weights. PTS is the only stat the rule judges, so this
  changes the secondary readings, not the decision.
- **Frozen once:** the boost's minutes model (alpha_same, alpha_other) is fitted
  on every season so far (new absences only, the same point estimates as
  `absence_fit.fit`) by the first NBA snapshot run after deploy. It's stored as
  `frozen:nba_calibrated` with the weights and the time, and never refitted.
  Only games that tip off after that time are scored.
- **Both projections from the same engine call:** off = live settings. Calibrated
  = the same call with w_absence set to the stat's weight, new absences only,
  using the frozen minutes model. The slice is the player-games where that call
  finds a rotation teammate newly Out on the live feed. ESPN's NBA feed has no
  Doubtful, so in practice it's Out.
- **Which snapshot:** the last live snapshot before tip-off (the daily
  16:00/22:00 UTC runs). DNPs and unsettled games are left out.
- **Blind:** `nba_shadow_report.py` (Model checks → nba-shadow) shows counts and
  the smallest detectable effect only. `--judge` refuses until 150 slice
  team-games are settled (2 days after the 150th tip-off). Stage 1 uses only
  those team-games. If it's underpowered (MDE > 0.10 PTS), only the MDE is
  printed and the test runs on to 300, where it's final. The data copy strips
  the calibrated numbers.

## QB role change: "starter lookback" (pre-registered 30 Nov 2026, before any run)

**The case.** Mac Jones (SF) took over from Brock Purdy in week 12. The week 14
projection was 61.7 passing yards against a posted 211.5. Seven of his last 10
games were backup appearances, with 0 to 5 yards in 0 to 9 snaps, so they're
averaged in as real games. The role-window mode that would have helped was
measured 5 Oct across all positions and stayed off. On passing yards it was
better on MAE, but n = 35 and calibration fell apart, because the spread came
from a handful of games.

**Variant (one):** `qb_starter_lookback`. For a QB who starts now but has fewer
than half starter games (15+ attempts) in his last 10, the form window becomes
his last 10 starter games, looking back up to 3 seasons. Everything after that
(decay, team discount, opponent, defence, spread) is unchanged. It needs at
least 3 such games, or nothing changes. "Starts now":
- Backtest: he led his team in pass attempts in its previous game.
- Live: a depth override if one is set, otherwise the same rule.

**Slice.** QB player-games from 2023 to the snapshot date where both of these
hold: he led the team in pass attempts in its previous game, and fewer than half
of his last up to 10 games (at least 3) were starter games. That's 41
player-games, counted before any run, and nothing in the definition looks at
the game being projected. The very first start after a switch can't be
identified from data before the game, so it isn't in the slice. Live, it's
covered by the depth chart.

**Markets.** PASSING_YARDS is primary. PASS_COMPLETIONS, PASS_ATTEMPTS and
PASSING_TDS are secondary. No trimming: the smallest off projections are
exactly the cases in question.

**Rule (as test A):**
- Off vs lookback, both as of the game date.
- Ship if the MAE improvement's 97.5% lower bound is above 0 (2,000 resamples;
  each player-game is its own team-game) AND calibration isn't worse by more
  than 1 point.
- MDE above 20 yards means underpowered, which is recorded as such.
- This is a new variant, and the 5 Oct test looked at the same population with
  a different model.

**Meanwhile, not a model change:** a QB whose current role differs from most of
his last 10 games (`role_changed`) is held out of Top Picks, Play of the Day
and the Playbook pool. His projection still shows on his own page.

## QB role change, run of 30 Nov 2026 (recorded as-is)

Snapshot exported 2026-11-05. The harness found **42** slice player-games;
the count before the run said 41. The two scripts break ties for "led the team
in attempts" differently. The lookback changed the window in 34 of the 42.

| market | MAE off → lookback | improvement [95% CI] | MDE | bias off → lookback | calErr off → lookback |
|---|---|---|---|---|---|
| PASSING_YARDS (primary) | 134.8 → 110.6 | **+24.2 [+1.8, +44.2]** | 30.0 | −108.6 → −37.2 | 33.9 → 18.2 |
| PASS_COMPLETIONS | 11.5 → 8.8 | +2.8 [+0.9, +4.5] | 2.5 | −10.1 → −3.9 | 35.7 → 18.2 |
| PASS_ATTEMPTS | 18.4 → 13.5 | +4.9 [+2.0, +7.5] | 4.0 | −16.6 → −6.4 | 36.7 → 16.3 |
| PASSING_TDS | 0.87 → 0.87 | −0.002 [−0.14, +0.12] | 0.19 | −0.53 → −0.12 | 18.6 → 5.7 |

**Reading, by the rule fixed before the run: PASSES.** The lower bound is
above 0 and calibration is better, not worse. It ships:
`qb_starter_lookback = True`.

The MDE (30 yards) is over the 20-yard bar. That bar exists so a fail isn't
read as "no effect". Here the effect was big enough to clear zero anyway. The
small sample is noted, not hidden.

**Still held out of featured picks (a product decision, not a model one):**
calibration error on this slice is still 18 points after the fix, against
about 4 overall. So a QB whose window needed the lookback (or whose role
changed) stays out of Top Picks, Play of the Day and the Playbook pool. His
own page shows the corrected projection.

## Pull toward the line (pre-registered 30 Nov 2026, before any run)

**Question.** When a book has posted a line, does moving our projection toward
it make the projection more accurate? The biggest gaps are usually the book
knowing something we don't (a new starter, an injury, the weather).

**Data.** Live projection snapshots, every league that has them:
- The last snapshot before kickoff per player, game and market.
- It must have a posted line (`line_source` "posted:…"), a settled actual, no
  DNP, and an sd above 0.
- The projection is the one users saw (`projected`). The shadow tests' numbers
  aren't used, and the data copy strips them anyway.
- **Source: the first stats snapshot exported after this pre-registration.**
  Nothing has been looked at before then.

**Variants (two), with d = projected − line:**
- **V1:** pred = line + w × d, one w per league.
- **V2:** the same, with w per league and gap bucket. The buckets are
  |d| ÷ max(line, 1) below 10%, 10–25%, 25–40%, and 40%+.
- Each w is the least-squares fit Σ d(actual − line) ÷ Σ d², clipped to 0–1.
  w = 1 means no change, and w = 0 means use the line.

**Walk-forward.** Weeks run Monday to Sunday by kickoff. In each league, every
week from the third on is scored with w fitted only on earlier weeks.

**Metric (primary): scaled absolute error.**
- Per row, the score is (|actual − off| − |actual − pred|) ÷ s_market.
- s_market is the mean |actual − line| for that market in the training weeks.
  If the market has fewer than 20 training rows, the league-wide value is used.
- Unitless, so markets pool.

**Uncertainty.**
- 2,000 resamples of team-games (cluster = league, team, game).
- 95% CI and MDE = 2.8 × SE.
- **Underpowered** if the MDE is above 0.02.

**Calibration at the posted line.**
- The chance of going over comes from over_probability(pred, sd, line, skewed)
  for each version.
- calErr is the weighted |hit rate − bin centre| over 10% bins.

**Rule, per league.**
- A variant passes if its 95% lower bound is above 0 (one-sided 97.5%, which
  is Bonferroni over the two variants) AND calErr isn't worse than off by more
  than 1 point.
- If both pass, V1 ships, because it's simpler. Otherwise whichever passes
  ships, or nothing.

**What ships.** For each passing league, w is refitted on all rows and frozen
in `core/line_pull.json`. Live projections with a posted line then show
line + w × d, with a breakdown step saying so. Without a posted line, nothing
changes.

**Reported too (secondary):** the fitted w's, improvement by gap bucket, and
results by market.

## Opponent by position, NFL-style, for the other sports (pre-registered 1 Dec 2026, before any run)

**Why.**
- The NFL adjusts for what the opponent allows **to this position or role**,
  over its last 6 games with recent games weighted up, shrunk and capped. It
  also shows "Allows the Nth-most … (last 6 games)".
- NBA uses the opponent's whole-team defence per stat.
- The generic engine (WNBA, NHL, MLB, CFB, soccer) uses what the opponent
  allows per stat to the whole team, over its last 10 games, flat.
- Daniel asked for the NFL approach everywhere.

**Variant (one), V1.**
- Position buckets: NHL F / D / G; WNBA G / F / C; soccer F / M / D / G;
  CFB QB / RB / WR / TE; MLB batter / pitcher, the market group. For MLB that
  makes V1 a recency-only change.
- The opponent's per-game total conceded to the subject's bucket, over its
  last 6 games before the game, with weights halving every 3 games.
- Divided by the league's per-team-game average for that bucket over the same
  180 days.
- Factor = 1 + (ratio − 1) × n ÷ (n + 6), capped ±15%, where n is the
  opponent's games in the window (at most 6).
- V0 is the current generic factor.

**Data.**
- The stats snapshot exported 2026-11-05. Its league tables haven't been used
  for any analysis.
- Per league (NHL, MLB, WNBA), 3,000 random player-games (seed 0) since
  2025-06-01.
- Each player-game needs a real workload: NHL TOI ≥ 10 min, MLB batter
  PA ≥ 3 or starter BF ≥ 15, WNBA minutes ≥ 15. It also needs at least 5
  earlier games.
- Projected as of the game date with V0 and V1.
- Markets: NHL SHOTS_ON_GOAL, POINTS, SAVES. MLB HITS, TOTAL_BASES,
  PITCHER_STRIKEOUTS. WNBA POINTS, REBOUNDS, ASSISTS.

**Metric and uncertainty.**
- Scaled improvement per row = (|a − V0| − |a − V1|) ÷ s_market, where
  s_market is the mean |a − V0| for that league and market.
- 2,000 resamples of team-games. 95% CI and MDE = 2.8 × SE. Underpowered if
  the MDE is above 0.02.
- Calibration error: the probability from each version's own distribution at
  lines of mean ± {0.5, 1, 1.5} sd.

**Rule, per league.** V1 replaces V0 if the 95% lower bound is above 0 AND
calibration isn't worse by more than 1 point. Otherwise V0 stays.

**CFB and soccer** have no history in this snapshot (their player data is new).
They use V1 only if it passes in at least 2 of the 3 tested leagues. Each
gets its own test once it has a season of data.

**NBA** is not in this test. Its whole-team defence comes from a separate
engine, and a position version needs its own plan.

**Shipped regardless (display, not model):** an NFL-style "Allows the Nth-most
… (last 6 games, X per game)" line on generic projections. It describes the
same numbers the active factor uses.

## Opponent by position, run of 1 Dec 2026 (recorded as-is)

Snapshot exported 2026-11-05, seed 0. The sample was split into contiguous
slices only to fit run time; it's the same fixed sample.

| league | rows | team-games | improvement (scaled) | 95% CI | MDE | calErr V0 → V1 |
|---|---|---|---|---|---|---|
| WNBA | 8,685 | 1,176 | −0.012 | [−0.016, −0.007] | 0.007 | 5.42 → 5.86 |
| NHL | 5,350 | 1,847 | −0.001 | [−0.003, +0.002] | 0.004 | 2.44 → 2.52 |
| MLB | 5,610 | 2,443 | −0.007 | [−0.009, −0.004] | 0.003 | 4.85 → 4.83 |

By market (MAE V0 → V1):
- WNBA: points 4.606 → 4.665, rebounds 1.862 → 1.891, assists 1.381 → 1.389.
- NHL: shots 1.076 → 1.075, points 0.555 → 0.556, saves 5.326 → 5.422
  (n = 146).
- MLB: hits 0.748 → 0.752, total bases 1.416 → 1.426, pitcher Ks
  1.823 → 1.832.

**Reading, by the rule fixed before the run: V0 stays in every league.**
- V1 is reliably **worse** in WNBA and MLB, with the whole CI below 0 and a
  powered test.
- NHL is a powered null: no difference either way.
- 0 of 3 leagues passed, so CFB and soccer stay on V0 as well.

Notes, not results: a 6-game, position-split sample is a lot noisier than 10
games of the whole side, and the shrinkage didn't make up for it here. The NFL
version earned its place on NFL data. That doesn't carry over. The "Allows
the Nth-most …" line ships with V0's numbers (the whole side, last 10), so
every sport now shows the NFL-style context.

## CFB and soccer in Top Picks: calibration check (pre-registered 2 Dec 2026, before any run)

**Why.**
- Top Picks, Playbook and Play of the Day skip CFB and soccer because
  `GAMELINES_PICK_MARKETS` (main.py) has no CFB or soccer groups.
- Their projections haven't been checked against results. NHL is the
  benchmark: it runs on the same generic engine and is already live.

**What is replayed.** The live pick rules from `_gamelines_top_picks`, as of
each game date, on settled games:
- Primary players only: within his team and position group, ranked by usage
  over the team's last 10 settled games before this one (last season's games
  count 0.25), top N by `props.PRIMARY`. He must have appeared in the game
  (a box-score row), because a prop on a player who doesn't play is void.
- The result: a player who appeared with nothing recorded for the market
  counts as 0, which is how a book settles it. The number of such rows is
  reported.
- The projection is `props.project(..., as_of=game date)`, the live V0
  engine. It needs 5+ earlier games.
- The line is the last-10 average rounded to a half point, as live picks use
  with no posted line. CFB and soccer have no stored lines, and NHL uses the
  same rule here so the leagues compare like for like.
- The live filters: line ≥ 0.5, gap ≥ 0.15 sd, the favoured side from
  over_prob, `top_picks.calibrated`, the side is offered, and a probability
  of 52–85%.
- Markets. CFB: passer PASSING_YARDS, rusher RUSHING_YARDS, receiver
  RECEIVING_YARDS and RECEPTIONS. Soccer: forward, midfielder and defender
  SHOTS and SHOTS_ON_TARGET, keeper SAVES. NHL: its live markets, skater
  SHOTS_ON_GOAL and POINTS, goalie SAVES.

**Data.**
- **Source: the stats snapshot exported 2 Dec 2026 01:29 UTC.** Its CFB and
  soccer tables haven't been used for any analysis.
- Three groups. CFB, games from 2024-08-01. Soccer, all six competitions
  pooled (whatever the backfill has loaded). NHL, games from 2025-10-01.
- Up to 3,000 random primary player-games per group (seed 0).

**Metric (primary): overconfidence.**
- The mean claimed probability minus the hit rate, in points, over every
  pick that passes the filters.
- Δ = the group's overconfidence minus NHL's.

**Uncertainty.**
- 2,000 resamples of team-games per group, cluster = (league, team, game),
  seed 0. The groups are resampled independently.
- 95% CI of Δ and MDE = 2.8 × SE.

**Rule, per group (CFB, soccer).**
- On if the upper 95% bound of Δ is at most 5 points, meaning not more than
  5 points more overconfident than NHL.
- Otherwise off. If the MDE is above 5 points, it's reported as
  underpowered, not as worse.

**What each outcome leads to.**
- **CFB passes:** passer PASSING_YARDS, rusher RUSHING_YARDS, receiver
  RECEIVING_YARDS and RECEPTIONS go into `GAMELINES_PICK_MARKETS`.
- **Soccer passes:** forward, midfielder and defender SHOTS and
  SHOTS_ON_TARGET, keeper SAVES go in, for all six competitions.
- **Fails:** stays off. The by-market and by-bin results show where, and a
  fix gets its own plan.
- **Underpowered:** stays off. The next check uses only games settled after
  this snapshot's export, with the same rule, so it isn't a re-run.

**Reported too (secondary):** each group's overconfidence with its CI, hit
rate by claimed-probability bin (52–59, 60–64, 65–69, 70–74, 75–79, 80–85)
and overconfidence by market.

**Known limits, stated before the run.**
- CFBD lists a player only under stat categories he recorded something in,
  so a CFB game where a primary player recorded nothing at all has no row
  and isn't in the sample. That flatters CFB overs slightly.
- Historical rosters aren't stored, so primary comes from usage only, not
  the current-roster filter live CFB and NHL use.

## CFB and soccer in Top Picks: calibration check, run of 2 Dec 2026 (recorded as-is)

Snapshot exported 2026-12-02 01:31 UTC, seed 0. Soccer had EPL, La Liga and
Bundesliga to date and 9 Serie A matches (the backfill is still running).

| group | picks | team-games | claimed | hit rate | overconfidence [95% CI] | Δ vs NHL [95% CI] | MDE |
|---|---|---|---|---|---|---|---|
| CFB | 1,670 | 1,208 | 63.3% | 55.8% | +7.5 [+4.9, +10.2] | −6.9 [−10.7, −3.3] | 5.4 |
| Soccer | 555 | 282 | 68.5% | 54.1% | +14.5 [+10.1, +18.9] | +0.0 [−5.0, +5.1] | 7.2 |
| NHL | 1,344 | 1,031 | 67.0% | 52.5% | +14.5 [+11.6, +17.3] | (benchmark) | |

Hit rate by claimed probability (claimed → hit, n):
- CFB: 52–59% 55.0 → 51.5 (557), 60–64% 61.9 → 57.6 (314),
  65–69% 67.0 → 56.7 (358), 70–74% 71.5 → 60.6 (401),
  75–79% 75.7 → 46.2 (39), 80–85% 81.0 → 0.0 (1).
- Soccer: 52–59% 54.5 → 40.6 (106), 60–64% 62.3 → 59.7 (72),
  65–69% 66.7 → 66.7 (69), 70–74% 72.1 → 64.1 (92),
  75–79% 76.4 → 50.2 (209), 80–85% 80.6 → 57.1 (7).
- NHL: 52–59% 54.7 → 47.2 (343), 60–64% 62.3 → 60.7 (173),
  65–69% 66.8 → 61.9 (168), 70–74% 72.3 → 54.4 (270),
  75–79% 76.2 → 48.0 (377), 80–85% 80.1 → 53.8 (13).

By market (claimed → hit, overconfidence, share of overs, n):
- CFB: passing yards 62.9 → 59.3, +3.6, 54% (243). Rushing yards
  64.3 → 62.9, +1.5, 40% (377). Receiving yards 63.2 → 54.2, +9.0, 42% (537).
  Receptions 63.0 → 50.7, +12.3, 45% (513).
- Soccer: shots 68.2 → 54.8, +13.4, 23% (356). Shots on target
  70.7 → 52.9, +17.8, 20% (138). Saves 65.5 → 52.5, +13.0, 26% (61).
- NHL: shots on goal 67.1 → 54.6, +12.5, 24% (872). Points 67.7 → 48.2,
  +19.4, 37% (394). Saves 62.5 → 51.3, +11.3, 51% (78).

Results counted as 0 (appeared, nothing recorded): CFB 2, soccer 0, NHL 0.

**Reading, by the rule fixed before the run.**
- **CFB passes.** The upper bound of Δ is −3.3, below the 5-point margin.
  CFB goes into Top Picks: passer PASSING_YARDS, rusher RUSHING_YARDS,
  receiver RECEIVING_YARDS and RECEPTIONS.
- **Soccer stays off, underpowered.** Δ is 0.0, but the upper bound is +5.1
  against a 5.0 margin, with an MDE of 7.2. The next check uses only games
  settled after 2026-12-02 01:31 UTC, with the same rule.

**Found after the run: pushes counted as misses.**
- The replay's line is the last-10 average to the half point, so about half
  the lines are whole numbers, and a result on the line is a push. The script
  counted a push as a miss. The site drops pushes when it grades, and the
  model's under probability, P(X ≤ line), even counts a push as an under
  win.
- That made every group look more overconfident, most where whole-number
  lines are common (shots, saves, receptions, points). The table above is the
  rule's metric as it ran, and the decisions stand: CFB passed even so, and a
  re-run of the same data can't turn soccer on.

**Exploratory (same snapshot and sample, re-run with pushes dropped, as the
site grades them; not the rule's metric):**

| group | pushes | overconfidence [95% CI] |
|---|---|---|
| CFB | 36 | +6.2 [+3.6, +8.7] |
| Soccer | 79 | +4.3 [+0.1, +8.7] |
| NHL | 158 | +6.4 [+3.7, +9.2] |

Notes, not results (no rule was attached to them):
- Graded the site's way, all three groups claim about 4 to 6 points more
  than they hit, and CFB is level with NHL. Most of NHL's +14.5 above was
  push accounting.
- Most of these picks are unders, and the misses sit in the higher bins.
  That fits the known dispersion issue that `top_picks.calibrated` only
  corrects above 70%.
- This replay prices every pick against the last-10 average. Live NHL picks
  use a posted line when one exists, so they may do better or worse than
  this. Any NHL change needs its own plan.

**Amendment for soccer's next check (fixed 2 Dec 2026, before any of its
data exists).** Pushes drop out, as the site grades them: overconfidence is
measured over graded picks only, for soccer and the NHL benchmark alike.
Everything else is unchanged: games settled after 2026-12-02 01:31 UTC, the
same replay, bootstrap, 5-point margin and outcomes.

**Soccer turned on by Daniel's override (2 Dec 2026). This is a decision,
not a pass.**
- Why: soccer's point estimate was level with NHL's (Δ 0.0), and NHL is live
  without ever having been checked. The miss was power (upper bound +5.1 vs
  5.0), not evidence that soccer is worse. Graded the site's way
  (exploratory, same data), soccer's Δ is −2.2 [−7.1, +2.9].
- What: forward, midfielder and defender SHOTS and SHOTS_ON_TARGET, keeper
  SAVES, in all six competitions. Nothing else.

**Soccer's fresh check is now keep-or-remove (fixed 2 Dec 2026, before any
of its data exists).**
- Data: games settled after 2026-12-02 01:31 UTC only, for soccer and the
  NHL benchmark. Every primary player-game in that window, with no
  3,000 sample cap.
- Pushes drop out (the amendment above). The replay, bootstrap and 5-point
  margin are unchanged.
- When: it runs once, the first time the window holds 600 or more soccer
  team-games with picks. That's counted from the replay without reading any
  results, and is about what an MDE of 5 needs (7.2 at 282).
- Rule: if the upper 95% bound of Δ is at most 5, soccer stays. Otherwise it
  comes out of Top Picks. There's no extension and no second run.

## Extra CFB and soccer markets in Top Picks (pre-registered 2 Dec 2026, before any run)

**Why.** These markets are tracked (player pages and the projection
archive) but not in Top Picks. Daniel asked which could go in. This check
decides each market separately.

**Markets (seven decisions).**
- CFB passer: PASS_ATTEMPTS, PASS_COMPLETIONS, PASSING_TDS.
- CFB rusher: RUSHING_ATTEMPTS, RUSH_REC_YARDS.
- Soccer, midfielders and defenders pooled: PASSES, TACKLES.

**What is replayed.** The same replay as the 2 Dec calibration check, with
the live line rule as of commit 43e1104: no posted line means the .5 line
nearest the last-10 average (`top_picks.stand_in_line`), so there are no
pushes. The NHL benchmark (its live markets) is replayed with the same rule.

**Data.**
- The stats snapshot exported 2026-12-02 01:31 UTC. None of these seven
  markets has been analysed on it. The 2 Dec check used the same games for
  other markets. This is a different question, not a re-run.
- Up to 3,000 primary player-games (seed 0) from the groups above only:
  CFB passers and rushers from 2024-08-01, and soccer midfielders and
  defenders. NHL as before (3,000, from 2025-10-01).

**Metric and rule, per market.**
- Overconfidence = mean claimed probability minus hit rate, in points.
  Δ = the market's overconfidence minus NHL's.
- 5,000 resamples of team-games, independent per market and for NHL.
- Seven decisions, so the bound is Bonferroni-adjusted: the one-sided
  99.64th percentile of Δ (1 − 0.025/7).
- **On** if that bound is at most 5 points. **Off** otherwise, reported as
  underpowered if the MDE (2.8 × SE) is above 5.

**What each outcome leads to.**
- **Passes:** the market goes into `GAMELINES_PICK_MARKETS` for its group.
  Soccer PASSES and TACKLES go in for midfielders and defenders.
- **Fails or underpowered:** it stays off Top Picks and stays tracked. An
  underpowered soccer market is re-checked with soccer's fresh check (games
  after 2026-12-02 01:31 UTC, same rule). An underpowered CFB market is
  re-checked on the 2027 season.

**Reported too (secondary, no decision):** the live pick markets (CFB 4,
soccer 3, NHL 3) under the .5 line rule, next to the 2 Dec numbers. This
shows how the line fix moved calibration.

## Extra CFB and soccer markets, run of 2 Dec 2026 (recorded as-is)

Snapshot exported 2026-12-02 01:31 UTC, seed 0, the .5 line rule (43e1104),
5,000 resamples. NHL benchmark: 2,222 picks, overconfidence +2.1.

| market | picks | team-games | claimed | hit rate | overconfidence | Δ vs NHL | bound (99.64%) | MDE | overs |
|---|---|---|---|---|---|---|---|---|---|
| CFB PASSING_TDS | 533 | 533 | 64.6% | 62.5% | +2.1 | −0.1 | +6.2 | 6.4 | 43% |
| CFB PASS_ATTEMPTS | 555 | 555 | 61.5% | 64.0% | −2.5 | −4.6 | +1.6 | 6.5 | 64% |
| CFB PASS_COMPLETIONS | 561 | 561 | 61.9% | 62.0% | −0.2 | −2.3 | +4.0 | 6.5 | 61% |
| CFB RUSHING_ATTEMPTS | 1,043 | 984 | 61.1% | 65.2% | −4.1 | −6.2 | −1.4 | 5.0 | 58% |
| CFB RUSH_REC_YARDS | 833 | 793 | 63.0% | 63.9% | −0.9 | −3.0 | +2.2 | 5.4 | 45% |
| Soccer PASSES | 926 | 342 | 61.9% | 65.2% | −3.3 | −5.4 | +0.0 | 5.8 | 51% |
| Soccer TACKLES | 888 | 350 | 64.5% | 63.5% | +1.0 | −1.1 | +4.2 | 5.4 | 33% |

**Reading, by the rule fixed before the run.**
- **On (six):** CFB pass attempts and completions (passers), rush attempts
  and rush + rec yards (rushers), and soccer passes and tackles (midfielders
  and defenders).
- **Off, underpowered: CFB passing TDs.** Its bound is +6.2 against 5, with
  an MDE of 6.4. It's re-checked on the 2027 season.

**Secondary, no decision: the live pick markets under the .5 line rule.**

| group | picks | claimed | hit rate | overconfidence [95% CI] | 2 Dec (whole-number lines, pushes dropped) |
|---|---|---|---|---|---|
| CFB | 1,975 | 62.7% | 58.6% | +4.0 [+1.6, +6.5] | +6.2 |
| Soccer | 908 | 64.2% | 61.3% | +2.8 [−0.9, +6.3] | +4.3 |
| NHL | 2,222 | 63.7% | 61.5% | +2.1 [+0.2, +4.1] | +6.4 |

- By market: CFB passing yards +4.2, receiving yards +7.8, receptions +2.9,
  rushing yards +0.9. Soccer shots +2.2, shots on target +3.9, saves +4.9
  (n = 89). NHL shots on goal +3.3, points −1.9, saves +10.2 (n = 80).
- Notes, not results: with .5 lines, every group's overconfidence fell. Most
  of the "4 to 6 points" on 2 Dec came from whole-number lines. CFB is now a
  little behind NHL (Δ +1.9 [−1.2, +5.1]), mostly from receiving yards. That
  decides nothing (CFB was decided on 2 Dec), but receiving yards is the
  market to watch.
