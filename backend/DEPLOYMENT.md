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
| `SEED_SECRET` | yes | Guards `POST /seed-database`. Change it from `changeme`. |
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
  -e SEED_SECRET=0eaa574ddf77156d8b1bbebc9f05b8b6 \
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

**Do not seed on deploy.** Seeding downloads hundreds of MB of parquet and
takes minutes; running it in a start command will trip deploy timeouts and
re-run on every restart.

Run it once, as a one-off job or shell on the deployed instance:

```bash
python database/data_seeder.py          # NFL
python database/basketball_seeder.py    # NBA
```

Or via the API, one sport at a time:

```bash
curl -X POST "https://<host>/seed-database?secret=$SEED_SECRET&sport=football"
curl -X POST "https://<host>/seed-database?secret=$SEED_SECRET&sport=basketball"
curl "https://<host>/seed-status"
```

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

## Automated weekly refresh

`.github/workflows/weekly-refresh.yml` reseeds production on a schedule:

| When (UTC) | Sports | Why |
|---|---|---|
| Tue 09:00 | both | After Monday Night Football, plus a few hours for nflverse to publish the week's stats release |
| Mon/Wed/Fri 11:00 | basketball | NBA plays most nights, so weekly is too coarse |

GitHub Actions rather than a Render cron job: cron jobs are a paid Render
feature and this has to work on the free tier. It also puts the run history
somewhere durable instead of scrolling past in a service log.

Repository secrets required (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `APP_URL` | `https://<your-service>.onrender.com`, no trailing slash |
| `SEED_SECRET` | must match `SEED_SECRET` on the Render service |

The workflow does three things a naive `curl` wouldn't:

1. **Wakes the service first.** Free instances spin down when idle; seeding a
   sleeping service times out on the first request. It also checks `/health`
   reports `"database":"ok"`, since a live service with a dead database would
   start a seed and fail halfway.
2. **Polls `/seed-status` to completion.** Seeding runs in a background task, so
   the POST returning 200 says nothing about whether it worked.
3. **Verifies the data actually moved.** A seed that "succeeds" while writing
   nothing is this project's signature failure — it happened for three
   consecutive runs when `DATABASE_URL` was unset. The final step fails the run
   if `/schedule` comes back empty.

`workflow_dispatch` runs it by hand, optionally for one sport.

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
