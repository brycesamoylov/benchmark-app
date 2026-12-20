"""Safely seed bundled School Index sources into existing review workspaces."""

import hashlib
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from packages.configuration import get_runtime_paths

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.models import SchoolIndexImport
from packages.school_index.service import apply_import, ensure_school_index_schema


def seed_workbook(database: Path, source: Path) -> dict:
    """Preserve existing user data and import a source only when its checksum is absent."""
    content = source.read_bytes()
    checksum = hashlib.sha256(content).hexdigest()
    with sqlite3.connect(database) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "dataset_versions" not in tables:
            return {"status": "no_portfolio"}
        if "school_index_imports" in tables:
            existing = connection.execute(
                "SELECT id FROM school_index_imports WHERE checksum = ?", (checksum,)
            ).fetchone()
            if existing:
                return {"status": "present"}
        backup = database.with_name(
            f"{database.stem}-before-school-index-{datetime.now(UTC):%Y%m%dT%H%M%S%f}.sqlite"
        )
        with sqlite3.connect(backup) as destination:
            connection.backup(destination)
    engine = create_engine(f"sqlite+pysqlite:///{database.as_posix()}")
    try:
        ensure_school_index_schema(engine)
        with Session(engine) as session:
            # Never resurrect a removed source or supersede a user's newer same-year import.
            later = session.scalar(
                select(SchoolIndexImport).order_by(SchoolIndexImport.applied_at.desc())
            )
            result = apply_import(
                session,
                content,
                source.name,
                checksum,
                get_runtime_paths().sources / "school-index-sources",
            )
            if later:
                seeded = session.scalar(
                    select(SchoolIndexImport).where(SchoolIndexImport.checksum == checksum)
                )
                from datetime import timedelta

                seeded.applied_at = later.applied_at - timedelta(seconds=1)
                session.commit()
            return {
                "status": result["status"],
                "statewide_rows": result["statewide_rows"],
                "portfolio": result["portfolio"],
            }
    finally:
        engine.dispose()
