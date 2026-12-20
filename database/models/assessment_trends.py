"""Assessment Trends import lifecycle and organization identity mappings."""

import enum
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from database.models.imports import _enum_values


class AssessmentSourceKind(enum.StrEnum):
    HISTORICAL_PORTFOLIO = "historical_portfolio"
    STATEWIDE_DISTRICT = "statewide_district"


class AssessmentTrendImport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One immutable assessment workbook import with reversible activation."""

    __tablename__ = "assessment_trend_imports"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", name="uq_assessment_trend_import_version"),
        Index("ix_assessment_trend_import_period", "source_kind", "applied_at"),
    )

    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), nullable=False, index=True
    )
    source_kind: Mapped[AssessmentSourceKind] = mapped_column(
        Enum(
            AssessmentSourceKind,
            native_enum=False,
            length=30,
            name="assessment_source_kind",
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    school_years: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    source_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    normalized_records: Mapped[int] = mapped_column(Integer, nullable=False)
    portfolio_matched: Mapped[int] = mapped_column(Integer, nullable=False)
    portfolio_expected: Mapped[int] = mapped_column(Integer, nullable=False)
    statewide_included: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    preview_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    actor: Mapped[str] = mapped_column(String(150), nullable=False, default="local-admin")
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssessmentOrganizationMapping(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A source-scoped academy/district mapping, separate from building aliases."""

    __tablename__ = "assessment_organization_mappings"
    __table_args__ = (
        UniqueConstraint("source_kind", "source_key", name="uq_assessment_org_mapping_source"),
        Index("ix_assessment_org_mapping_status", "source_kind", "status"),
    )

    source_kind: Mapped[AssessmentSourceKind] = mapped_column(
        Enum(
            AssessmentSourceKind,
            native_enum=False,
            length=30,
            name="assessment_mapping_source_kind",
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    source_key: Mapped[str] = mapped_column(String(300), nullable=False)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_code: Mapped[str | None] = mapped_column(String(10))
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    district_id: Mapped[UUID | None] = mapped_column(ForeignKey("districts.id"), index=True)
    portfolio_school_id: Mapped[str | None] = mapped_column(String(150), index=True)
    match_method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    manually_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
