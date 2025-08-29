# database/db_updater.py
# This script now primarily handles the connection to our local PostgreSQL database.

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# --- Database URL for PostgreSQL ---
DATABASE_URL = "postgresql://user:password@localhost:5432/field_day_db"

# Create the SQLAlchemy engine
engine = create_engine(DATABASE_URL)  # no SQLite-specific arguments

# SessionLocal class for creating sessions
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

if __name__ == '__main__':
    print("Database connection configured for PostgreSQL.")
    print("You can now build your API endpoints to read from this database.")
