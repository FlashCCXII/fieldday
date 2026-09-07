# database/db_updater.py
# Shared SQLAlchemy engine/session used by the API.

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Load environment variables from a .env file (for local development).
# Note: this does NOT override variables already present in the environment,
# so a deployment's real DATABASE_URL always wins over a stray .env file.
load_dotenv()

# --- Database Connection ---
# No silent fallback. This previously defaulted to
# "postgresql://user:password@localhost:5432/field_day_db", which meant a
# deployment with a missing or misspelled DATABASE_URL would start up
# "successfully" and then fail on every query - the startup handler catches
# connection errors and only logs a warning, so the service reports healthy
# while nothing works. Failing loudly at import time is far easier to diagnose.
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set.\n"
        "  Local:  add it to backend/.env (see docker-compose.yml for the "
        "local connection string).\n"
        "  Render: create a Postgres instance, then set DATABASE_URL on the "
        "web service to its Internal Database URL."
    )

engine = create_engine(
    DATABASE_URL,
    # Recycle connections before managed Postgres drops them, and verify a
    # connection is alive before handing it out - free/shared tiers close idle
    # connections aggressively, which otherwise surfaces as random
    # "server closed the connection unexpectedly" errors after idle periods.
    pool_pre_ping=True,
    pool_recycle=300,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
