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

## Notes

- Python is pinned to **3.11**: `nfl_data_py` requires `pandas<2`, which has
  no wheels for 3.12+. `numpy<2` is pinned for the same ABI reason.
- Deploys are coupled: a frontend change requires rebuilding the whole image.
  That's the accepted trade-off for a single service.
- Static assets are served by FastAPI, not a CDN. Fine at this scale; if asset
  latency ever matters, put a CDN in front rather than splitting the deploy.
