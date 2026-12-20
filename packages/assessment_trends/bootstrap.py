"""Seed bundled Assessment Trends workbooks into a reviewer database."""

from pathlib import Path

from packages.configuration import get_runtime_paths

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.models import AssessmentTrendImport
from packages.assessment_trends.service import apply_import, ensure_schema, preview_import


def seed_workbooks(database: Path, workbooks: list[Path]) -> list[str]:
    """Apply absent bundled checksums while preserving local imports and goal edits."""
    engine = create_engine(
        f"sqlite+pysqlite:///{database.resolve().as_posix()}",
        connect_args={"check_same_thread": False},
    )
    ensure_schema(engine)
    statuses: list[str] = []
    for workbook in workbooks:
        content = workbook.read_bytes()
        with Session(engine) as session:
            preview = preview_import(session, content, workbook.name)
            existing = session.scalar(
                select(AssessmentTrendImport).where(
                    AssessmentTrendImport.checksum == preview["checksum"]
                )
            )
            if existing is not None:
                statuses.append("present")
                continue
            result = apply_import(
                session,
                content,
                workbook.name,
                preview["checksum"],
                get_runtime_paths().sources / "assessment-trend-sources",
            )
            statuses.append(str(result["status"]))
    engine.dispose()
    return statuses
