# database/base.py
# This file defines a single, shared Base class for all SQLAlchemy models.
from sqlalchemy.orm import declarative_base

# All models in the application will import and inherit from this Base.
Base = declarative_base()
