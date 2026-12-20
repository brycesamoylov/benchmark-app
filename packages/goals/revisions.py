"""Resolve versioned goal metadata while preserving snapshot compatibility."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import DatasetVersion, GoalCatalogRevision, GoalRevisionStatus


def published_goal_metadata(session: Session, version: DatasetVersion) -> dict[str, Any]:
    """Return the latest published goal revision or the immutable import fallback."""
    revision = session.scalar(
        select(GoalCatalogRevision)
        .where(
            GoalCatalogRevision.dataset_version_id == version.id,
            GoalCatalogRevision.status == GoalRevisionStatus.PUBLISHED,
        )
        .order_by(GoalCatalogRevision.revision.desc())
    )
    if revision is not None:
        return dict(revision.metadata_json)
    metadata = (version.metadata_json or {}).get("goals")
    return dict(metadata) if isinstance(metadata, dict) else {}


def latest_goal_revision_number(session: Session, version: DatasetVersion) -> int:
    """Return the highest persisted goal revision number for a dataset version."""
    revision = session.scalar(
        select(GoalCatalogRevision.revision)
        .where(GoalCatalogRevision.dataset_version_id == version.id)
        .order_by(GoalCatalogRevision.revision.desc())
    )
    return int(revision or 0)
