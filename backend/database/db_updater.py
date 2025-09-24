# database/db_updater.py
# This version is updated to use an environment variable for the database URL.

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Load environment variables from a .env file (for local development)
load_dotenv()

# --- Database Connection ---
# Use the environment variable for the database URL.
# Fallback to a local PostgreSQL instance if not set.
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://user:password@localhost:5432/field_day_db")

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
