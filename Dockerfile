# Single-service image: the React build is served by FastAPI, so there is one
# container, one URL and no CORS configuration in production.

# ---------- Stage 1: build the frontend ----------
FROM node:22-alpine AS frontend

WORKDIR /app/frontend

# Install deps first so this layer caches unless the lockfile changes.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./

# Vite inlines VITE_* variables at BUILD time - they cannot be injected when
# the container starts. They must therefore arrive as build args. This is safe:
# Firebase web config is designed to be public (access is controlled by
# Firebase security rules, not by hiding these values). Never pass a genuine
# secret this way; it would end up in the JS bundle.
ARG VITE_FIREBASE_API_KEY
ARG VITE_FIREBASE_AUTH_DOMAIN
ARG VITE_FIREBASE_PROJECT_ID
ARG VITE_FIREBASE_STORAGE_BUCKET
ARG VITE_FIREBASE_MESSAGING_SENDER_ID
ARG VITE_FIREBASE_APP_ID

ENV VITE_FIREBASE_API_KEY=$VITE_FIREBASE_API_KEY \
    VITE_FIREBASE_AUTH_DOMAIN=$VITE_FIREBASE_AUTH_DOMAIN \
    VITE_FIREBASE_PROJECT_ID=$VITE_FIREBASE_PROJECT_ID \
    VITE_FIREBASE_STORAGE_BUCKET=$VITE_FIREBASE_STORAGE_BUCKET \
    VITE_FIREBASE_MESSAGING_SENDER_ID=$VITE_FIREBASE_MESSAGING_SENDER_ID \
    VITE_FIREBASE_APP_ID=$VITE_FIREBASE_APP_ID \
    # Empty = same origin. api.js uses ?? so "" is respected rather than
    # falling back to localhost.
    VITE_API_URL=""

RUN npm run build

# ---------- Stage 2: Python runtime ----------
# 3.11 specifically: nfl_data_py needs pandas<2, which has no wheels for 3.12+.
FROM python:3.11-slim

# One BLAS/OpenMP thread. numpy's OpenBLAS otherwise starts a thread - each
# with its own buffers - per core it can SEE, which on a shared host is far
# more than this container's slice; on a 512MB instance that is an OOM kill
# (the CFB game page returned 502 after ~25s). The app's linear algebra is
# small enough that one thread is also the fastest option.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    OPENBLAS_NUM_THREADS=1 \
    # glibc gives each thread its own malloc arena; on a 512 MB box that
    # fragmentation alone measured ~70 MB (backend/core/heavy.py).
    MALLOC_ARENA_MAX=2 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1

WORKDIR /app

# libpq for psycopg2; build-essential is only needed while pip compiles, then
# removed to keep the image small.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./

# The built SPA lands where main.py looks for it (backend/static).
COPY --from=frontend /app/frontend/dist ./static

# Run as a non-root user.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/health" || exit 1

# Shell form so $PORT expands - hosting platforms assign it at runtime.
CMD uvicorn main:app --host 0.0.0.0 --port $PORT
