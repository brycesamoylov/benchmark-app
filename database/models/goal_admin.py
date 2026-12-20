"""Versioned goal-catalog revisions for the local administration workflow."""

import enum
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _enum_values(enum_class: type[enum.Enum]) -> list[str]:
    return [str(member.value) for member in enum_class]


class GoalRevisionStatus(enum.StrEnum):
    """Lifecycle state for one goal-catalog revision."""

    DRAFT = "draft"
    PUBLISHED = "published"
    SUPERSEDED = "superseded"


class GoalCatalogRevision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An auditable snapshot of goal wording and explicit evaluation rules."""

    __tablename__ = "goal_catalog_revisions"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "revision", name="uq_goal_catalog_revisions_version_revision"
        ),
        Index(
            "ix_goal_catalog_revisions_version_status",
            "dataset_version_id",
            "status",
            "revision",
        ),
    )

    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), nullable=False, index=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[GoalRevisionStatus] = mapped_column(
        Enum(
            GoalRevisionStatus,
            native_enum=False,
            length=20,
            name="goal_revision_status",
            values_callable=_enum_values,
            create_constraint=True,
        ),
        nullable=False,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(150), nullable=False, default="local-admin")
    source_revision: Mapped[int | None] = mapped_column(Integer)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
