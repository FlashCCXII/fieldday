# Field Day: notes for Claude

Read this first, every session. Then `git log --oneline -10` and `git status`.

Field Day (fielddayplays.com) is a sports projections site: player props for
NFL, NBA, WNBA, NHL, MLB and soccer, with Top Picks, Play of the Day, the
Playbook slip builder, My Picks and Past Weeks. It's one Render web service:
FastAPI + SQLAlchemy + Postgres, serving a React/Vite/Tailwind build.
GitHub: FlashCCXII/fieldday (private).

## Hard rules

- **Never push.** Commit locally; Daniel pushes. Identity:
  `git -c user.name="Daniel Ajayi" -c user.email="daniel8ajayi@gmail.com" commit ...`
- **No secrets anywhere:** no API keys, tokens, Stripe keys or passwords in chat,
  code, commits or logs. They live in Render env vars and GitHub secrets. The
  production `DATABASE_URL` contains a password: never print, paste or commit it.
  Don't read `.env` files.
- **Production is read-only to Claude.** No attacks or exploit tests against
  the live site; read-only GETs of public endpoints only. The Render connector:
  logs, deploys, metrics and read-only SQL. Never change env vars, services or
  deploys unless Daniel asks for that exact change. IDs (not secrets): workspace
  "My Workspace" `tea-d2u8iovdiees73cmvv2g`, web service `fieldday`
  `srv-da95qk8n74is73eudrm0` (auto-deploys on every push to main), Postgres
  `fieldday-db` `dpg-da964uh42hec73erq8gg-a`. Pass `workspaceId` on each call.
- Never enter credentials or passwords on Daniel's behalf.
- Bet backups (`backend/*.sql`) and the stats snapshot (`snapshot/`) stay out of git.
- A new database table must be classified in `backend/database/snapshot.py`
  (INCLUDE = stats, EXCLUDE = anything about users). `tests/test_snapshot.py`
  fails otherwise.

## Layout

- `backend/main.py`: app, schedules, slates, rosters, Top Picks (`_finish_picks`).
- `backend/football/`, `basketball/`, `gamelines/` (WNBA/NHL/MLB/soccer): models + projection engines.
- `backend/core/`: shared math, security middleware, experience filter, absence model, clock, leagues.
- `backend/hub/`: home, Play of the Day, discovery (Hot & Cold), directory, cache.
- `backend/playbook/`: slip generator. `billing/`: Stripe. `availability/`: injury feed + poller.
- `backend/history/archive.py`: projection snapshots (what the model said, when) + settling.
- `backend/analysis/`: studies, backtests, model checks. `backend/database/`: seeders, snapshot export.
- `frontend/src/`: `pages/`, `components/`, `copy/index.js` (all user-facing text), `hooks/`, `utils/`.
- `DESIGN.md` (repo root): the redesign's design rules, The Sheet (chosen 2 Dec 2026).
  New UI follows it. `docs/DESIGN-SYSTEM.md` describes the old UI until the redesign ships.
- `docs/`: `ABSENCE-ANALYSIS-PLAN.md` (pre-registered studies and results),
  `UX-AUDIT.md` (checklist), `DESIGN-SYSTEM.md`, audits.

## Running things

- Setup in a fresh sandbox: `bash scripts/agent-setup.sh` (Python deps + unpacks a snapshot).
- Backend tests are plain scripts (no pytest), on temp SQLite. All of them, with the guard:
  ```bash
  cd backend && failed=""; for f in tests/test_*.py; do python "$f" > /tmp/$(basename $f).log 2>&1 || failed="$failed $f"; done; echo "FAILED:$failed"
  [ -z "$failed" ] && git ... commit ...
  ```
  Never commit with a failing test.
- Frontend: `cd frontend && ulimit -n 65536 && npm test && npm run lint && npm run build`.
  EMFILE ("too many open files") is a flake: rerun. Don't reinstall node_modules
  from Linux (they're Mac binaries).
- Copy rules (enforced by `copyLint.test.js`): plain words, short sentences, no
  semicolons, no dashes as punctuation, no banned hype phrases. All UI text goes
  through `copy/index.js`.
- React fast-refresh lint: component files export only components. Helpers
  go in their own module.

## Data for studies

- **Offline (preferred):** the Data snapshot workflow exports the stats tables to
  SQLite. Daniel drops the zip in `snapshot/`; `scripts/agent-setup.sh` unpacks it
  to `/tmp/fieldday.sqlite`. Then:
  `cd backend && DATABASE_URL=sqlite:////tmp/fieldday.sqlite python analysis/<study>.py`
  Check `_snapshot_meta.exported_at` for freshness before trusting results.
- **Production:** the Model checks workflow (manual; options listed at the top of
  `.github/workflows/model-checks.yml`). Daniel starts it and pastes the summary.
- Other workflows: `tests.yml` (push/PR), `projection-snapshots.yml`,
  `weekly-refresh.yml` (Data refresh: box scores, schedule, injuries),
  `odds-refresh.yml`, `data-snapshot.yml`. GitHub Actions minutes are limited:
  prefer the offline snapshot.

## How studies are run (non-negotiable)

1. **Pre-register** in `docs/ABSENCE-ANALYSIS-PLAN.md` before any run: metric, slice,
   variants, bootstrap, decision rule, and what each outcome leads to.
2. Cluster bootstrap by **team-game**, never by row. Report the 95% CI and the
   MDE (2.8 × SE). Underpowered is not "no effect".
3. **Record results as-is** in the plan before changing anything. A re-run of the
   same data is exploratory and can't ship.
4. Nothing turns on in the engine unless it passed its rule. Weights default to off.
5. **The shadow tests are blind** until their `--judge` says they're due:
   NFL tiered (`nfl_shadow_report.py`, end of the 2026 regular season and 120
   slice team-games, whichever is later) and NBA calibrated
   (`nba_shadow_report.py`, 150 slice team-games). Never compute off-vs-candidate
   errors early, by any route. The snapshot strips the candidates' numbers for
   this reason.

## Working with Daniel

- He gives numbered specs. He wants pushback when something is wrong or untested,
  and plain answers (yes/no first when he asks yes/no).
- Big specs go in stages, with tests, a build and a commit at the end of each stage.
- After building: say what changed and what he needs to do (push, which workflow
  to run), briefly.

## Open threads (keep this current; last updated 2 Dec 2026, evening)

**Waiting on Daniel**
- **Redesign (audit Phase 4), stage 1 done 2 Dec:** The Sheet's tokens, Archivo +
  IBM Plex Mono, team badges with the contrast rule (utils/color.badgeColors),
  the masthead and the five-tab bar (Today, Games, Hot & Cold, Playbook, More),
  /hot-cold as its own page, and Home ("Today's sheet": play rows with the
  highlighter, Form, Games by league, Your picks). Shared parts live in
  components/sheet/ and utils/sheet.js. Every other page has the new tokens and
  fonts but its old layout until its stage. Daniel's notes on Home (done,
  e09493e): Play of the Day is its own card at the top; Over/Under written out
  (never o4.5); the "Ours" column is "Expected"; logo is Ink (icons regenerated).
  Also from Daniel: no late-results note on Home; "Projected", not "Expected".
  Stage 2 done (3778fdd): Top plays (every row marked: each is a top play),
  Games, the game page (score line, top plays, Team props table out on the
  page, rosters). Review: https://claude.ai/artifact/7qEMQj51uWiiVWzUAGKxW7
  Feature names are title case everywhere (Daniel): Top Plays, Play of the
  Day, Hot & Cold, Past Weeks, My Picks, Pick Slip, Team Props (DESIGN.md).
  Stage 3 done: the projection view, Hot & Cold board, Playbook, Players
  (search first, Tonight's Players), Discover (Popular Picks, Leaderboard),
  Community (people, Following), Past Weeks. The market detail's chances are
  a POST, so the GET-only preview proxy can't show them; check on the site.
  Stage 4 done (2-3 Dec): shared parts (empty states, results, stat strip),
  Pick Slip, My Picks, player page, teams, Past Plays of the Day, Settings,
  sign-in, About, profiles, Find any player, legal pages. /design retired;
  PickCard, Badge, PlayerAvatar removed. Only AdminPage and the dev-mode
  Past Weeks view keep old styles (internal). The redesign is complete
  pending Daniel's review and push.
  Raynaud (fixed 3 Dec): his line history was RIGHT (0 games this season;
  SAC has played 20, one player id). The bug was Hot & Cold showing his
  last 10 from last April as a 10-of-10 streak (Aday Mara the same).
  core/experience.drop_returning_trends now applies the returning-player
  rule to every league's Hot & Cold. Top Picks already had it (fb77305);
  2 Dec's Play of the Day was frozen before that deployed.
  Preview with live data: a scratch Vite config proxying GETs to
  the public site (VITE_API_URL=/prodapi), screenshots over the DevTools protocol
  (headless Chrome won't lay out narrower than ~500px from the command line).
- **cron-job.org results jobs** (America/Chicago, same token as the odds
  jobs): POST weekly-refresh.yml dispatches {"ref":"main","inputs":{"target":
  "results"}} at 16:30, 21:45, 23:45, 01:45, 04:30 daily, plus Sundays 15:45
  and 19:45 (three jobs: 21:45/23:45/01:45, 04:30/16:30, Sun 15:45/19:45).
  Until then, results land only with the 09:00 UTC run. **Not firing as of 2 Dec
  20:30 UTC:** no workflow_dispatch run since 00:15 UTC, and the 8 NBA games of
  1 Dec were still unscored (the 06:34 UTC daily run came before the NBA source
  had them). Cause found 3 Dec: the results jobs' URL pointed at
  odds-refresh.yml (GitHub 422 "Unexpected inputs provided: target").
  It must be .../actions/workflows/weekly-refresh.yml/dispatches. Daniel
  to fix all three results jobs; confirm a Data refresh workflow_dispatch
  run appears after the next one.
  Also: Odds refresh cancelled at 15:00 and 22:00 UTC on 2 Dec (watch the
  "Warm home + discovery" step).
- **Archive prune** (history.archive prune): dry-run first via the Projection
  snapshots workflow action "prune", then "prune-apply" ONLY with Daniel's OK.
  159,597 of 326,123 rows (~100 MB) on 2 Dec. No disk autoscaling (his call).
- **Render skipped deploys** of green commits twice (942d362/6bffe9e, and
  8c651ed/4bf97a5 before). Deploy by hand when a green commit doesn't go live.
- Render auto-deploys after CI checks pass (autoDeployTrigger checksPass).
  fb928e0 went live 1 Dec 23:59 UTC with everything before it. Commits
  8c651ed and 4bf97a5 passed Tests but never got a deploy of their own; if a
  green commit doesn't deploy again, check Render's events for it.
- Push b3dcdbd onwards (everything through the latest commit). Before 15:00
  UTC 2 Dec if possible: the soccer aliases matter for the morning Odds
  refresh, and the slate fix (43e1104) brings back NHL Top Picks, which are
  empty while 30 Nov's NHL games stay unsettled. 5 of 6 were still unscored
  at 02:00 UTC 2 Dec. Find out why the NHL refresh hasn't settled them.
- Data refresh → epl (full) until the soccer backfill finishes (on 2 Dec:
  EPL, La Liga, Bundesliga to date, Serie A 9 matches, Ligue 1 and UCL none).
  CFB is complete: 2023-2026.
- **Line-pull test data is here.** Daniel's manual snapshot (exported
  2026-12-02 01:31 UTC) is the first after the 30 Nov pre-registration, so
  line_pull_test.py runs on it, once. Not run yet.

**Generic props speed + ladder (1 Dec, b3dcdbd)**
- The ladder (props.ladder) is centred on the projection, up to 241 rungs.
  It used to start at mean - 3 sd and stop at 40 rungs, so yardage markets
  showed a fair line far below the projection (Arch Manning 78.5 vs 191).
- League averages and opponent tables are built once for every market and
  shared across requests for an hour (props._shared; clear_caches() for
  tests that change data mid-run). Same numbers, checked old vs new.
- Daniel hit the rate limit (429) while testing lines: every off-ladder line
  was a request. Watch for it again now that lines price from the ladder.

**CFB/soccer in Top Picks, Playbook, Play of the Day (2 Dec)**
- Checks are pre-registered in the plan doc (analysis/picks_calibration_check.py;
  `--extra` for the second). Each replays the live pick rules against the
  stand-in line, with NHL as the benchmark.
- Live now. CFB: passer PASSING_YARDS, PASS_ATTEMPTS, PASS_COMPLETIONS.
  Rusher RUSHING_YARDS, RUSHING_ATTEMPTS, RUSH_REC_YARDS. Receiver
  RECEIVING_YARDS, RECEPTIONS. Soccer: F/M/D SHOTS, SHOTS_ON_TARGET
  (Daniel's override), M/D PASSES, TACKLES (passed), keeper SAVES (override).
- Off: CFB PASSING_TDS (underpowered, re-check on the 2027 season). It's
  tracked in the archive anyway.
- Soccer's fresh check is keep-or-remove for the overridden shots and saves.
  It uses games after 2026-12-02 01:31 UTC, no pushes, no 3,000 cap, and runs
  once at 600 soccer team-games with picks. The script needs a settled-after
  filter and a count-only mode first.
- **Whole-number lines fixed (43e1104):** with no posted line, the line is
  the .5 nearest recent form (top_picks.stand_in_line). Under that rule,
  overstatement is NHL +2.1, soccer +2.8, CFB +4.0 (CFB receiving yards
  +7.8, NHL saves +10.2 on n=80). The earlier "4-6 points everywhere" was
  mostly whole-number lines and pushes.
- Tracked (projection archive, 98f5616): CFB pass attempts, TDs, rush + rec
  yards. Soccer passes and tackles for M/D, and every Top Picks market. CFB
  settles with the projection's zero-fill. Projection snapshots run as two
  parallel jobs (core / cfb-soccer), with logs live. Check the first runs after
  the push: the single job hit 45 min on 3 of the last 6 runs.

**Top Picks speed (2 Dec)**
- After 3521c51 deployed, the all-sports board took ~45 s to rebuild in
  production (~10.5K queries locally: NBA 5.3K, NFL 1.6K, NHL 1K, soccer
  2.2K; CFB is CPU). It rebuilt in a visitor's request every 10 minutes,
  because every injury poll "changed" something (ESPN's NFL "Active" churn)
  and deleted the cache. HEAVY_CONCURRENCY=1 made game pages wait behind it.
- Fixed: stale copies are served and rebuilt in the background
  (heavy.in_background, hub cache REFRESHERS, /top-picks route). The board
  takes a slot per league, and rebuilds yield to waiting requests. Injury
  updates refresh picks only when out / uncertain / ok changes.
- Next lever if it's still slow: NBA's Top Picks runs ~5.3K queries.

**Odds for soccer/CFB (2 Dec diagnosis)**
- No soccer lines were stored because no run had both soccer included AND a
  window reaching a match. The 15:00 UTC morning run (72h for soccer) on 1 Dec
  predates 1a78c6e, which added the leagues. Midday is 4h and pre-game 8h.
- The one soccer match in a window (Ipswich @ Coventry, 18:00 run) returned
  0 lines for 0 credits, so `us_dfs` posted nothing for it. Read the 2 Dec
  15:00 run per match. Credits drop and there are lines: works. Credits flat:
  DFS books don't carry soccer props (needs another region, more credits).
  Credits drop but there are 0 lines: check unmatched names.
- Team aliases (odds/matching.py TEAM_ALIASES) cover the 8 clubs the logs
  showed. UCL short names likely to miss in January: København, Union SG,
  Slavia Praha, Olympiakos, FK Kairat, Paphos FC. Add them from the log's
  "? no game for" lines, not by guessing.
- Odds refresh: two runs (30 Nov 22:00, 1 Dec 18:00) were cancelled at 15
  min in the "Warm home + discovery" step (normally 5-6 min). Lines were
  already saved. 1 Dec 18:01 also had lock timeouts on league_games
  migrations, likely the long CFB Data refresh. Watch it.

**CFB refresh history (1 Dec)**
- Two full runs hit the 90-minute limit. Cause: ORM rows expired at every
  weekly commit and were re-read one SELECT each (~1,000+ round trips a
  week). Now plain values: 3 statements a week. 70-minute budget
  (`--budget-min`), logs print live (PYTHONUNBUFFERED).
- Current teams come from CFBD's 2026 roster (`seed_current_teams`): the box
  score wins for anyone who's played this season, transfers move, players
  on no roster are cleared. CFB is in props.ROSTERED_LEAGUES. On 1 Dec,
  14,663 players whose last game was 2023-2025 still had a team.

**Check after the deploy (read-only, Render connector)**
- Memory stays well under 512 MB (`get_metrics` memory_usage). Expect ~310 MB.
- The first NFL snapshot run after deploy (daily 16:00/22:00 UTC) fills
  `nfl_games.forecast_wind` for upcoming outdoor games. The run log line is
  "[nfl] weather: N forecast". If N is 0, the NWS response format differs
  from football/weather.py.
- Mac Jones' PASSING_YARDS snapshot now comes from his starts (expect roughly
  240-255). He's held out of featured picks.

**Shadow tests (blind: counts and power only until `--judge` says due)**
- NBA calibrated (D2): frozen 6 Nov. Status on 30 Nov: 144/150 slice
  team-games, MDE 0.105 (bar 0.10). Count by the report's definition (last
  pre-tip-off snapshot in the slice, settled, played), not "any shadow row",
  which said ~319 and was wrong. ~6 a day, so 150 lands about 1 Dec and is
  due ~3 Dec, once settled. If the MDE is still > 0.10 then, stage 1 prints
  only "underpowered" and it runs on to 300 (late Dec). Run nba-shadow-judge
  only when the status says due. Record the result in the plan as-is.
- NFL tiered: frozen 5 Nov, 51 slice team-games by 30 Nov. Due at the end of
  the 2026 regular season and 120, whichever is later.

**New player data (30 Nov)**
- CFB player props come from CFBD `/games/players`. CFBD's terms allow
  commercial use. The daily CFB refresh loads this season (about 15 calls). A
  "full" Data refresh for cfb backfills 3 more seasons (about 70 calls; the free
  tier allows 1,000 a month).
- Soccer player props come from ESPN's undocumented JSON (gamelines/espn_soccer.py),
  about 35 calls a match. **ESPN's terms don't grant commercial use.** Daniel is
  asking ESPN, and it comes out if they refuse. The daily run loads the last 5
  days. A "full" Data refresh for epl backfills the season, resumably, with a
  30-minute budget per run.
- Odds for CFB and soccer props are fetched (1 Dec), capped at 72 hours ahead.
  `ODDS_LEAGUES` isn't set as a repo variable, so the workflow default (which
  includes them) is what runs. Watch the monthly credit total: it's estimated
  at 16-20K against the 20K plan.
- Soccer players are one player across competitions (gamelines/soccer_identity.py).

**Opponent adjustment (1 Dec):** all sports adjust for the opponent.
- The NFL uses the opponent's defence by position.
- NBA and the generic engine (WNBA, NHL, MLB, CFB, soccer) use the
  opponent's whole-side record, which is V0.
- The NFL-style by-position version (V1) was pre-registered and tested on
  WNBA, NHL and MLB. It was worse or no different, so V0 stays everywhere
  (plan doc).
- Every sport now shows the NFL-style "Allows the Nth-most …" line.
- NBA by position would need its own plan.

**Done, no action:** the NFL injury history refresh (marker set 7 Nov).

**Next work, in order (Daniel picks)**
1. "Pull toward the line": PRE-REGISTERED and built 30 Nov
   (analysis/line_pull_test.py). Runs once, on the FIRST stats snapshot
   exported after that commit. Then record the result as-is, and if a league
   passes, freeze w in core/line_pull.json and apply it live.
2. RB/WR "new starter": when the starter is Out and he's next on the depth
   chart, project from his high-snap games or the position's starter average.
   Same idea as the QB lookback.
3. Weather: a stronger wind effect (season split) and rain, using NOAA's free
   historical data. Open-Meteo's free tier is non-commercial, so it's out.
4. Smaller: the NBA boost window mixes seasons for a team's first 10 games.
   QB passing-TD projections looked low on some featured picks (Herbert 0.6,
   McCarthy 0.5). An NBA "full roster" plan (phase D found those games
   over-projected).
