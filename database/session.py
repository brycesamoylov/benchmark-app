"""SQLAlchemy engine and session factory.

Reads `DATABASE_URL` directly from the environment (matching
`apps.api.core.config.Settings.database_url`'s default) rather than
importing from `apps.api`, so this package stays a dependency of the
API layer rather than the other way around.
"""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/academic_platform",
)

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_session() -> Session:
    """Return a new SQLAlchemy session bound to the configured engine."""
    return SessionLocal()
