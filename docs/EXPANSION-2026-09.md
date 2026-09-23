# Adding CFB, MLB and EPL/UCL: what each actually needs

*22 September 2026. An evaluation, not a build: what each sport requires, what
the codebase has to change first, and the decisions that are yours.*

## Summary

1. **Generalise on *league*, not *sport*, before adding anything.** The app
   already has a `sport_registry` (added after the bet-history bug), but it's
   keyed on `Sport.FOOTBALL` / `Sport.BASKETBALL`. CFB breaks that on day one:
   "FOOTBALL" no longer tells you which tables to read. The bet row has one
   column per league per entity (`nfl_game_id`, `basketball_game_id`, …), so
   each new league adds three more nullable columns and another branch in 5
   backend files. This is the fix to make once, before CFB.
2. **Build a generic game-lines layer, not a CFB extension of `football/`.**
   I'd push back on the `league` field inside the football module (reasons in
   §2). Three of the three new sports start with game lines, and a
   league-agnostic *teams / games / ratings* core serves all of them.
3. **Measure game lines before shipping any.** There's no backtest of
   moneyline, spread or total in the repo for any sport. Every existing
   backtest is player props. For sports that are game-lines-only, that's the
   whole product unmeasured. Build the harness first, scored against closing
   lines, and use it on NFL, which has closing lines already seeded.
4. **Order:** foundations (about 2 weeks) → CFB → then MLB *or* EPL/UCL, your
   call (§6). My lean: **EPL/UCL game lines next, then MLB built properly over
   the winter for 2027.** Don't chase this postseason (§4).

---

## 1. The cross-cutting work

### What's hardcoded today (measured)

| Where | What | Size |
|---|---|---|
| `core/models.py` `Sport` enum | `BASKETBALL`, `FOOTBALL`, a Postgres enum type, so adding values needs `ALTER TYPE` | 1 type |
| `Bet` columns | `basketball_{player,team,game}_id`, `nfl_{player,team,game}_id` | 6 columns, 85 references in 10 files |
| Branches on `Sport.X` | `main.py` (11), `bet_linking.py` (3), `bet_resolution.py` (2), `sport_registry.py` (4), one analysis script | 21 |
| API routes | `/players`, `/teams`, `/projections/*` are implicitly NBA; `/nfl/*` is NFL | 14 league-specific routes |
| Frontend | `"nba"`/`"nfl"` literals in 12 files (`useProjections`, `ProjectionPage`, `LeagueSwitch`, `league.js`…) | ~24 sites |
| Refresh workflow | Job choices `both / football / basketball / injuries`; settlement maps `football → nfl`, `basketball → nba` | 1 workflow |

On the brief's item 4: the refresh is **already daily** (changed on 22 Sept),
not every Tuesday. A daily 09:00 UTC run covers NFL, NBA, MLB, EPL and UCL
calendars for results and settlement. What doesn't fit is *pre-game* inputs
that land hours before start: MLB lineups and probable pitchers (~2–4 h before
first pitch) and soccer team sheets (~1 h before kickoff). So the change isn't
"a second fixed day". It's a per-league registry of jobs, each with its own
trigger, gated on whether the league is in season.

### The design

**A `League` registry keyed on `nfl | nba | cfb | mlb | epl | ucl`**, replacing
`Sport` as the thing code branches on. Each entry declares:

- tables (or the generic tables, §2) and how games store their sides (id vs abbr);
- the markets it supports and which engine prices each;
- **refresh jobs**: `results` (daily), `pregame` (lineups/probables, a window
  before start), `injuries`, each with an in-season calendar;
- **odds mapping**: provider sport key (`americanfootball_ncaaf`,
  `baseball_mlb`, `soccer_epl`, `soccer_uefa_champs_league`), and which markets
  the provider actually carries for that league;
- the settlement function.

**Bets become `(league, game_ref, subject_kind, subject_ref)`**. They stop
carrying one column per league. Old rows are backfilled from the existing
columns in a migration, and those columns stay read-only for a release. This
is the same class of fix as bet-history item 1, made structurally impossible
rather than patched a third time.

**Routes become `/{league}/…`**, with the current routes kept as aliases. The
audit already proposed this as `/v2/{league}`. The frontend reads its league
list from `GET /leagues`, so a new league adds no literals.

**Odds**: the audit's plan (a cron pull into `odds_snapshots`) holds. The
provider mapping above lives in the league registry, so "this league has no
props at this book" is data, not an `if`. The Odds API covers all six leagues;
its cost is *markets × regions* per request, and player props are fetched one
event at a time. Game lines for six leagues at 3 markets × 1 region, pulled
once a day, is ~540 credits/month, just over the free 500. The $30 tier
(20,000) covers several pulls a day plus MLB props.

**Effort:** ~1 week. It touches bets (migration), resolution, linking, routes,
the workflow and the frontend league list. It ships with nothing user-visible
except that NFL and NBA keep working, which the existing 740 backend test assertions check.

---

## 2. A generic game-lines core (and why not a `league` column in `football/`)

The brief suggests extending `football/` with a `league` field for CFB. I'd
advise against that, for three reasons:

1. **Blast radius.** `NFLGame`/`NFLTeam` are referenced **104 times across 17
   backend files**. Put CFB rows in those tables and every one of those
   queries needs a `league` filter. Miss one and NFL screens show college
   games. The abbreviations collide too: `MIA` and `BUF` are both NFL and FBS
   teams, and NFL games key their sides by abbreviation. That is the id-overlap
   bug again.
2. **What's shared is small.** Game-lines-only CFB uses no players, depth
   charts, snaps, injuries or props. That's most of `football/`. It's
   structurally identical at the *player* level, which is exactly the level
   we're not building.
3. **The NFL team engine is the wrong model for CFB anyway** (§3).

Instead: league-agnostic tables `teams(league, …)`, `games(league, …)` and
`team_ratings(league, team, as_of, …)`, plus one **game-lines engine**
(ratings → expected margin and total → spread / total / moneyline
probabilities through the existing ladder machinery). CFB, EPL/UCL and MLB game
lines all use it with league-specific rating models. NFL and NBA stay on their
current tables. Moving them over is optional later work, not a prerequisite.

**The game-lines backtest** belongs here, built once:

- walk-forward, like the prop backtest;
- scored on margin/total MAE, calibration of cover and over probabilities,
  and **against the closing line**. If the model's fair spread is further from
  the result than the book's closing line, it has no edge.

Be ready for the honest answer: closing lines on game markets are the most
efficient prices in sports betting, and a box-score model will almost
certainly not beat them. The product value is still real: a fair line, a
probability, "how we got here". But the app shouldn't imply an edge it can't
show. The harness can run on NFL today, because `spread_line`/`total_line` are
seeded, and that's the first measurement of the existing game lines.

---

## 3. CFB (game lines only). Cheapest, and the right first sport.

**Data: CollegeFootballData (CFBD).** Free key at 1,000 calls/month includes
games, team stats, historical **betting lines** and advanced metrics.
Opponent-adjusted metrics and weather start at **$1/month** (5,000 calls). A
daily refresh is a handful of calls, and a 4-season backfill is a dozen, so the
free tier fits and $1 buys the adjusted metrics. Official Python client:
`cfbd`.

**Volume: agreed, not a concern.** ~130 FBS teams × ~12 games is ~850 FBS
games (~1,700 team-games) a season. With FCS opponents and 4 seasons of history (3 back + current: NIL and the
portal turn rosters over too fast for older seasons to mean much) it's low tens of
thousands of rows.

**Model: opponent-adjusted ratings, not recency averages.** This is the part
that doesn't transfer from NFL. The NFL team engine is recent points
for/against plus a defence multiplier. In CFB a 56–3 win over an FCS school
and a 24–21 loss to a top-10 team say opposite things about the same team,
and raw averages read them backwards. The standard approach is a rating
fitted on margins with the opponent in the equation (ridge-regression SRS, or
Elo with margin), plus home field and a preseason prior (returning production,
recruiting) that fades as games are played. Early-season CFB is mostly prior.
Spread = rating difference + home field. Total = adjusted offence vs adjusted
defence.

**Markets:** spread, total, moneyline. Bets settle from final scores, the
same path as NFL team bets.

**Season timing:** it's about week 4 now. Built in ~2 weeks after the foundations,
it covers conference play, bowls and the CFP through January.

**Effort:** ~1.5–2 weeks after §1–2 (data, ratings model, backtest against
CFBD's lines, screens).

---

## 4. MLB. Timely, but the timing is the trap.

**Dates (2026):** Wild Card Series starts **Tuesday 29 Sept**, a week from
today. Division Series from 3 Oct. World Series from 23 Oct, a Game 7 on
31 Oct. That's roughly 40 games in total, then nothing until spring training
(late February) and Opening Day (late March 2027).

**Option (a), playoff push.** One week gets *game lines only*, unvalidated:
there's no time to backtest a run model, and the postseason is ~40 games of
atypical baseball (short benches, bullpens emptied, aces on short rest). Props
with platoon, park and lineup adjustments aren't a one-week job done honestly.
It would show numbers nobody can vouch for, in front of real bets, then go
dark for five months.

**Option (b), build properly for 2027. My recommendation.** Backtest on
2023–2026 regular seasons (~9,700 games), use this postseason as a soft
smoke test of the pipeline (ingest, lineups, settlement), and launch on
Opening Day with validated game lines plus a first set of props. Nothing is
lost: postseason bets were never going to tell us whether the model works.

**Data:**

- **MLB Stats API** (`statsapi.mlb.com`, Python wrapper `MLB-StatsAPI`).
  Official, no key: schedule, **probable pitchers, lineups**, game logs,
  splits. Its terms allow "individual, non-commercial, non-bulk use" only;
  anything commercial needs MLBAM's written authorisation. Fine for Field Day
  as it is, and a hard stop if it ever charges money. Worth writing down now.
- **pybaseball**: actively maintained again. Statcast, FanGraphs, Baseball
  Reference. Use it for model features (batted-ball quality, handedness
  splits), not the live pipeline.
- Store game logs, not pitches: ~90k batter and pitcher game rows a season is
  fine. Statcast pitch-level is ~700k rows a season. Aggregate it off-box and
  keep features only.

**Factors: agreed, the list is different in kind.** Your list is the right
starting set: platoon splits, park factors, starting pitcher and recent form,
bullpen fatigue, lineup slot (plate appearances), and wind for outdoor parks
on HRs. Two additions matter as much as any of those:

- **Plate appearances as the volume term.** A batter prop is really rate ×
  opportunities. Lineup slot and the opposing starter's expected innings set
  the opportunities. It's the same shape as NFL snaps and NBA minutes, so the
  existing usage machinery is the right template.
- **Umpire and catcher for strikeout props** are measurable but second-order.
  Leave them out of v1.

Run the same measure-before-you-build discipline as the NFL work: one factor
at a time, walk-forward, paired bootstrap, and ship only what clears it.
Wind is the cautionary example: it helped only once measured on the games
where it acts, and it does nothing live without a forecast.

**Markets v1:** moneyline, run line, total. Props: pitcher strikeouts and
outs (the most modelable), then batter hits and total bases. HR props are
low-frequency and noisy; leave them for later.

**Effort:** foundations reused; ~3–4 weeks for game lines, backtest and
pipeline; props another ~3 weeks. There's comfortable time before March.

---

## 5. EPL / UCL. The biggest modelling lift, the most even calendar.

**Model: new, agreed.** Goals are rare, discrete events, so projections
should come from a **Poisson goal model**: each side's expected goals from
attack and defence strengths plus home advantage. The standard refinement is
Dixon–Coles, which corrects the independent-Poisson model's under-counting of
0–0 and 1–1 draws and adds time decay. Every game line falls out of the same
two numbers: 1X2 (the three-way result, *including the draw*, which no current
market has), totals, both-teams-to-score, and Asian handicaps. It isn't the
recency engine with new data. It's a different engine that the game-lines
core (§2) hosts.

**Game lines only first: agreed.** Player props (scorer, shots on target,
cards) are low-frequency and depend on lineups announced an hour before
kickoff. Keep them as phase 2.

**UCL calendar:** the league phase runs mostly Tuesday–Wednesday nights between EPL
weekends through January, then knockouts. For *results and settlement*, a
daily run already handles that. The irregularity bites in two places:
cross-competition modelling and fixture congestion. UCL sides meet opponents
the model has never seen them play (domestic form in another league), so team
strengths need a **cross-league rating** (club Elo, or a shared-parameter
model across leagues) rather than a separate EPL and UCL model. Rest days are
also a real input: a side playing Saturday–Tuesday–Saturday rotates.

**Data:**

- **football-data.org**: free forever for 12 competitions **including the
  Premier League and Champions League**. Fixtures, results, standings; no
  detailed player stats on free. 10 requests/minute is plenty for a daily job.
- **xG** (understat / FBref via `soccerdata`) improves the strengths
  materially, since goals are noisy and xG is steadier. It's scraping, so
  check each site's terms before depending on it. Paid APIs (API-Football)
  become worth it only for props.
- Odds: The Odds API carries `soccer_epl` and `soccer_uefa_champs_league`.

**Effort:** ~3–4 weeks after foundations, most of it the model and its
backtest (draw calibration is where these models go wrong).

---

## 6. Build order and the decisions that are yours

**Decided 22 Sept 2026:** MLB is built for 2027, with this postseason as a
pipeline smoke test only. EPL/UCL comes next after CFB.

**Progress:**

| Piece | Status |
|---|---|
| League registry (`core/leagues.py`), `GET /leagues` | Done (`d728101`) |
| Generic bet refs (`league`, `game_ref`, `subject_*`), write hook + backfill | Done (`d728101`); legacy columns still authoritative for NFL/NBA |
| Settlement / linking dispatched by league; no sport `else` fall-through in bet paths | Done (`d728101`) |
| Game-lines backtest vs closing line; NFL team engine gets `as_of` | Done (`b53d00b`). **Run it:** `python analysis/backtest_game_lines.py --league nfl` |
| Refresh workflow planned from the registry; drift test | Done |
| Frontend league switcher from `/leagues`; sport glyph fall-through fixed | Done |
| First backtest result (NFL, 600 games) | Book beats model on spread (MAE 10.0 vs 10.9) and total (10.6 vs 11.5); model adds no information (slope ≈ 0); its side covers ~50% |
| NFL game lines anchored on the posted line (`football/game_lines.py`) | Done: spread, total, team points, moneyline centre on the market; model shown as "our model"; probabilities from a normal around the market |
| CFB data: generic tables + CFBD seeder (sign-checked) | Done (`0d8fd12`) |
| CFB model: opponent-adjusted ratings + backtest loader | Done (`103c351`) |
| CFB backtest (600 games, 2024-26) | Book beats model on spread (MAE 12.2 vs 14.5), model adds no information; totals near-even (12.5 vs 12.8), slope CI includes 0. Prior-season weight 0.35/0.2/0.1: no measurable difference. SDs measured: 15.46 / 15.81 / 11.06 |
| CFB routes, settlement, linking, screens | Done. Behind `FIELDDAY_PREVIEW_LEAGUES=cfb` until the backtest is reviewed |
| `/{league}/…` routes for NFL/NBA | Not started; they keep their routes (generic leagues use `/leagues/{id}/…`) | Lands with CFB, whose screens use the generic game-lines routes |

| Step | What | Effort | Why here |
|---|---|---|---|
| 1 | League registry, generic bets, `/{league}` routes, per-league jobs | ~1 wk | Every sport after this is additive, not another branch |
| 2 | Game-lines core + backtest against closing lines (run on NFL first) | ~1 wk | Three new sports start with game lines, and none are measured today |
| 3 | **CFB** game lines | ~1.5–2 wk | Cheapest, data includes lines, season running through January |
| 4a | **MLB** for 2027 (postseason as smoke test) | ~6 wk, before March | Most factor work; plenty of runway |
| 4b | **EPL/UCL** game lines | ~3–4 wk | Live by late November if next after CFB; season runs to May |

**Decision 1: MLB timing.** (a) Game-lines-only push for this postseason,
unvalidated, starting 29 Sept, or (b) build properly for 2027 with the
postseason as a pipeline test. I recommend (b).

**Decision 2: after CFB, MLB or EPL/UCL?** If you want a new sport *live
this autumn*, EPL/UCL is the one that can be: its season runs to May, while
MLB's next meaningful games are in March. If you'd rather spend the autumn on
the sport with more props upside, MLB. My lean: EPL/UCL game lines next, then
MLB over the winter, which lines up with both calendars.

**Decision 3: odds budget.** Free (500 credits) doesn't cover a daily
game-lines pull across six leagues. The $30/month tier does, with room for
MLB props. Needed only once odds ingestion is built.

**Decision 4: MLB data terms.** The official MLB API is non-commercial only.
Fine now, but if Field Day ever charges, MLB needs a licensed feed. Worth
knowing before investing six weeks.

---

## Sources

- MLB 2026 postseason dates: [MLB.com](https://www.mlb.com/news/2026-mlb-playoff-and-world-series-schedule), [CBS Sports](https://www.cbssports.com/mlb/news/2026-mlb-playoff-schedule-bracket/)
- CFBD tiers (free 1k calls incl. betting lines; $1 tier adds opponent-adjusted metrics and weather): [collegefootballdata.com/api-tiers](https://collegefootballdata.com/api-tiers)
- football-data.org free coverage (PL, CL among 12): [football-data.org/coverage](https://www.football-data.org/coverage); 10 req/min: [TheStatsAPI summary](https://www.thestatsapi.com/blog/football-data-org-free-tier-limits-2026)
- The Odds API plans and coverage: [the-odds-api.com](https://the-odds-api.com/); usage cost (markets × regions, props per event): [v4 docs](https://the-odds-api.com/liveapi/guides/v4/)
- MLB Stats API terms: [MLBAM copyright notice](http://gdx.mlb.com/components/copyright.txt); wrapper: [MLB-StatsAPI](https://github.com/toddrob99/MLB-StatsAPI)
- pybaseball maintenance: [jldbc/pybaseball](https://github.com/jldbc/pybaseball)


## CFB: how to try it, and how it goes live

1. **Seed locally** (needs `CFBD_KEY` in your shell; about 15 calls):
   `python database/cfb_seeder.py --full`. Every season must pass the spread
   sign check or it stops with an error and stores nothing.
2. **Backtest**: `python analysis/backtest_game_lines.py --league cfb`, and
   again with `--prior-weight 0.2` and `--prior-weight 0.1` to test how much
   last season should count in the NIL/portal era. Copy
   the measured SDs into `gamelines/pricing.py` (CFB's are provisional).
3. **Preview** the screens locally: start the API with
   `FIELDDAY_PREVIEW_LEAGUES=cfb` and CFB appears in the league switcher.
4. **Go live**: set `status="live"` on CFB in `backend/core/leagues.py`. The
   daily refresh then runs `cfb:results` (already wired) and the switcher
   shows CFB for everyone. Nothing else changes.
