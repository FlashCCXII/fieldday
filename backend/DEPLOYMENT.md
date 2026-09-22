# Deployment

Field Day deploys as a **single service**: the React build is baked into the
backend image and served by FastAPI. One container, one URL, no CORS config
and no separate frontend deploy.

## Architecture

```
Dockerfile (repo root)
├── stage 1  node:22   →  npm ci && vite build      →  frontend/dist
└── stage 2  python:3.11
              ├── pip install -r backend/requirements.txt
              ├── COPY backend/            →  /app
              └── COPY dist from stage 1   →  /app/static   ← FastAPI serves this
```

`main.py` mounts `/assets` and registers a catch-all **last**, so every API
route is matched first and anything left over returns `index.html` — which is
what makes a browser refresh on `/history` work instead of 404ing.

## Environment variables

Set at **runtime** (backend):

| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | yes | Postgres connection string. The app raises on startup if unset rather than falling back to a default. |
| `FIREBASE_PROJECT_ID` | yes | e.g. `fieldday-sports` |
| ~~`SEED_SECRET`~~ | no | Obsolete. `POST /seed-database` was removed; delete the variable from the service. |
| `PORT` | auto | Injected by the host; the container binds to it. |

Set at **build time** (frontend, passed as `--build-arg`):

`VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`,
`VITE_FIREBASE_STORAGE_BUCKET`, `VITE_FIREBASE_MESSAGING_SENDER_ID`,
`VITE_FIREBASE_APP_ID`

Vite inlines `VITE_*` values into the bundle when it builds — they **cannot**
be supplied at container start. That's why they're build args, not runtime env.
This is safe for Firebase web config, which is public by design (access is
controlled by Firebase security rules). Never pass a real secret this way; it
would be readable in the JS bundle.

`VITE_API_URL` is deliberately set to `""` in the Dockerfile, meaning
"same origin". `api.js` reads it with `??` rather than `||` so an empty string
is respected instead of falling back to localhost.

## Build and run locally

```bash
docker build \
  --build-arg VITE_FIREBASE_API_KEY=AIzaSyAJc8J8PngwI7c7caVOTU8IWDr94-Anh84 \
  --build-arg VITE_FIREBASE_AUTH_DOMAIN=fieldday-sports.firebaseapp.com \
  --build-arg VITE_FIREBASE_PROJECT_ID=fieldday-sports \
  --build-arg VITE_FIREBASE_STORAGE_BUCKET=fieldday-sports.firebasestorage.app \
  --build-arg VITE_FIREBASE_MESSAGING_SENDER_ID=788128957085 \
  --build-arg VITE_FIREBASE_APP_ID=1:788128957085:web:eff7aef2cf083aad388a74 \
  -t fieldday .

docker run --rm -p 8000:8000 \
  -e DATABASE_URL='postgresql://fieldday:fieldday@host.docker.internal:5433/fieldday' \
  -e FIREBASE_PROJECT_ID=fieldday-sports \
  fieldday
```

Then open http://localhost:8000 — the UI and API are both there.

## Hosting

Any platform that builds a Dockerfile works. Whichever you pick:

1. Point it at the **repo root** (the Dockerfile expects `frontend/` and
   `backend/` as siblings), not at `backend/`.
2. Provision Postgres and set `DATABASE_URL`.
3. Add the six `VITE_*` build args.
4. Health check path: `/health` (returns DB connectivity, not just liveness).

### Firebase authorised domains

After deploying, add the new domain in Firebase Console → Authentication →
Settings → Authorised domains, or Google sign-in will fail with
`auth/unauthorized-domain`.

## Seeding

**Do not seed on deploy.** Running it in a start command will trip deploy
timeouts and re-run on every restart.

```bash
python database/data_seeder.py           # incremental when history exists
python database/data_seeder.py --full    # truncate and rebuild every season
python database/basketball_seeder.py     # NBA
```

### Incremental vs full

The default is incremental: fetch the **current season only** and write it with
`INSERT ... ON CONFLICT DO UPDATE`. Nothing is deleted, so a failure leaves
yesterday's data in place instead of an empty database.

A full rebuild re-downloads six seasons of play-by-play — roughly 1.5–2GB in
pandas — to rewrite rows that haven't changed since 2021, and it `TRUNCATE`s
*first*. That ordering is why a mid-run crash is catastrophic rather than
merely unhelpful, and it is what emptied the NFL tables for two days in
September.

`--full` is still needed when a schema change has to be backfilled (a new stat
column is NULL for older seasons until you rebuild). `choose_mode()` also picks
full on its own when the database is empty or a season is missing, so a first
run does the right thing without a flag.

The whole current season is re-fetched each time rather than just the newest
week. The NFL issues stat corrections days after a game and nflverse revises
earlier weeks to match; one season is cheap enough that catching those is worth
more than the saving.

Incremental depends on ids being stable across runs — there has to be something
to conflict ON. That's why `nfl_games.id` is derived from
`(season, week, away, home)` rather than assigned in arrival order, and why the
stats tables carry unique indexes on their natural keys.

There is no seeding endpoint on the API any more: `POST /seed-database` was
removed because a public URL that truncates tables is a liability (see
`docs/AUDIT-2026-09.md`, 0.3). To seed production by hand, use the weekly
workflow's **Run workflow** button, or run the seeder locally with the
production `DATABASE_URL`. `GET /seed-status` still reports recent runs.

Both seeders print their connection target on startup — check it says the
database you expect. They previously fell back to a localhost default when
`DATABASE_URL` was unset and silently seeded the wrong database.

### Reseeding and tracked bets

Seeding clears the reference tables with `TRUNCATE ... CASCADE`. Postgres
propagates that CASCADE into any table holding a foreign key to them — which
used to include `bets`, so **every reseed silently deleted the user's entire
bet history**. The FKs from `bets` into the seeded tables have been dropped
(`database/schema_migrations.py` removes them on boot, idempotently) and the
model now declares those columns as plain integers. User data is no longer in
the blast radius of a data refresh.

For the same reason `nfl_teams.id` and `nfl_games.id` are now **derived from the
source data** rather than handed out in arrival order. A tracked bet stores
`nfl_game_id` so it can be settled against the box score, which only means
anything if that id survives the next seed. Team ids come from the abbreviation
sort; game ids from `(season, week, away, home)`. NBA ids were already stable —
they're ESPN's.

## Schema changes

`create_all()` creates missing *tables* and never alters an existing one, so a
new column on an existing model is invisible to a database that already has that
table. `database/schema_migrations.py` runs additive DDL at startup
(`ADD COLUMN IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`,
`ALTER TYPE ... ADD VALUE IF NOT EXISTS`) and is safe to run on every boot.

If a change ever needs to be destructive or order-sensitive, that's the point to
introduce Alembic rather than extend that file.

## Automated daily refresh

`.github/workflows/weekly-refresh.yml` (named "Data refresh" in the Actions tab;
the filename predates the daily schedule) reseeds production:

| When (UTC) | What | Why |
|---|---|---|
| Daily 09:00 | full incremental refresh, both sports, then settle bets | After the night's games (MNF/TNF end ~04:00-05:00), with time for nflverse to publish. Daily because injury reports change through the week |
| Wed-Sat 22:00 | NFL injury report only (`--injuries-only`) | After practice reports and Friday's final designations. A minute or two |
| Sun 15:00 | NFL injury report only | Before the 1pm ET kickoffs |

Each run's summary reports how many injury designations changed since the
last run. If the evening runs never change anything, remove their cron lines.
Game-day inactives (90 minutes before kickoff) are too late for this feed.

GitHub Actions rather than a Render cron job: cron jobs are a paid Render
feature and this has to work on the free tier. It also puts the run history
somewhere durable instead of scrolling past in a service log.

**The seeder runs on the GitHub runner, not on the web service.**

It used to POST to `/seed-database` and let Render do the work. That cannot
work on the free tier. `nfl.import_pbp_data` for four seasons is roughly 50,000
rows by 380 columns per season — 1.5–2GB in pandas, against a 512MB instance.
On 15 September 2026 the football seed was OOM-killed about sixty seconds in,
*after* `create_and_clean_tables()` had already run `TRUNCATE`. Because
`seed_status` is an in-memory dict, the restarted service reported a clean idle
state, which the workflow read as success. `nfl_games` stayed empty for two
days and the failure surfaced as a *basketball* error on an unrelated run.

A GitHub runner has 7GB of RAM and 14GB of disk, and a crash there fails the
run loudly instead of leaving a truncated database behind.

Repository secrets required (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `DATABASE_URL` | the **External** Postgres URL, with `?sslmode=require`. The Internal URL only routes from inside Render's network. |
| `APP_URL` | optional — `https://<service>.onrender.com`, used only for the final "does the app see it" check |

`SEED_SECRET` is obsolete: the endpoint it guarded has been removed. Delete the
variable from the Render service.

The workflow verifies the result by **reading the database directly**
(`.github/scripts/verify_seed.py`) rather than trusting the seeder's exit code.
A seed that "succeeds" while writing nothing is this project's signature
failure — it has now happened twice, once through a wrong `DATABASE_URL` and
once through an OOM kill, and neither announced itself. The run fails if any
seeded table is empty, or if the NFL has no upcoming fixtures.

`workflow_dispatch` runs it by hand, optionally for one sport.

### Settling bets

After seeding, the workflow runs `.github/scripts/resolve_bets.py`, which
settles every user's pending bets against the box scores that just landed.
That timing is deliberate: a bet is undecidable until its game has a score and
decidable the moment it does.

It talks to the database rather than calling `POST /bets/resolve`, because that
endpoint is scoped to `current_user` behind Firebase auth and a cron job has no
user session. It imports the API's own `resolve_bet`, so the button on the Bet
History page and the sweep can't disagree about what a bet is worth.

It does **not** run `if: always()` — a failed seed means stale or missing box
scores, and settling against those would write wrong results that nothing would
ever revisit. Bets that can't be settled yet are normal and don't fail the run;
bets that can *never* settle automatically are reported as a warning.

### Spreads are stored as a margin

`SPREAD` records the team's **margin**: positive means they won by that much.
`OVER 3.5` means "wins by 4 or more". This is not how a sportsbook quotes a
line — a book writes the favourite as `-3.5` — and the difference is
deliberate.

The two engines used to disagree with each other. NFL returned
`team_score - opponent_score`; NBA returned its negation to match betting
convention. The same prop therefore carried opposite signs per sport, so a
stored line of `-3.5` meant "favoured by 3.5" in one and "underdog by 3.5" in
the other. That is why spreads couldn't be settled automatically at all.

As a margin, a spread is an ordinary number and `OVER`/`UNDER` means what it
means everywhere else, so the resolver needs no special case.

Bets placed before this change carry `line_basis = NULL` and are **never**
settled automatically — the convention they were entered in isn't recoverable
from the row, and a guess would mark real bets won or lost at random. They're
flagged `auto_resolvable: false` so the UI can ask for a manual result.

### Checking a run afterwards

Each attempt is recorded in the `seed_runs` table and surfaced by
`GET /seed-status` under `recent_runs`, with per-table row counts. The
in-memory status alone wasn't enough: it's lost on restart, and a free instance
spins down when idle, so an overnight failure was invisible by morning.

```bash
curl -s "https://<host>/seed-status" | python -m json.tool
```

Watch `row_counts.upcoming_fixtures`. Zero means the app has no games to show
and will fall back to the last completed slate.

## Notes

- Python is pinned to **3.11**: `nfl_data_py` requires `pandas<2`, which has
  no wheels for 3.12+. `numpy<2` is pinned for the same ABI reason.
- Deploys are coupled: a frontend change requires rebuilding the whole image.
  That's the accepted trade-off for a single service.
- Static assets are served by FastAPI, not a CDN. Fine at this scale; if asset
  latency ever matters, put a CDN in front rather than splitting the deploy.
