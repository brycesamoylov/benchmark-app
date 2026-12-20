"""Dataset provenance and import execution models."""

import enum
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _enum_values(enum_class: type[enum.Enum]) -> list[str]:
    return [str(member.value) for member in enum_class]


class ImportStatus(enum.StrEnum):
    """Lifecycle states for an importer execution."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class DatasetVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An immutable, checksummed release of one source dataset."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        CheckConstraint("row_count IS NULL OR row_count >= 0", name="nonnegative_row_count"),
        UniqueConstraint("dataset", "version", "checksum", name="uq_dataset_version_checksum"),
        Index("ix_dataset_versions_dataset_school_year", "dataset", "school_year"),
    )

    dataset: Mapped[str] = mapped_column(String(150), nullable=False)
    version: Mapped[str] = mapped_column(String(100), nullable=False)
    school_year: Mapped[str | None] = mapped_column(String(9))
    source: Mapped[str] = mapped_column(Text, nullable=False)
    checksum: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    row_count: Mapped[int | None] = mapped_column(Integer)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column("metadata", JSON)

    import_jobs: Mapped[list["ImportJob"]] = relationship(back_populates="dataset_version")
    historical_imports: Mapped[list["HistoricalImport"]] = relationship(
        back_populates="dataset_version"
    )


class ImportJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One attempt to process a dataset version through an importer."""

    __tablename__ = "import_jobs"
    __table_args__ = (
        CheckConstraint("rows_read >= 0", name="nonnegative_rows_read"),
        CheckConstraint("rows_written >= 0", name="nonnegative_rows_written"),
        CheckConstraint("rows_rejected >= 0", name="nonnegative_rows_rejected"),
        CheckConstraint(
            "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at",
            name="valid_dates",
        ),
        Index("ix_import_jobs_status_created_at", "status", "created_at"),
        Index("ix_import_jobs_importer_dataset_version", "importer_name", "dataset_version_id"),
    )

    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), nullable=False
    )
    importer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[ImportStatus] = mapped_column(
        Enum(
            ImportStatus,
            native_enum=False,
            length=20,
            name="import_status",
            values_callable=_enum_values,
            create_constraint=True,
        ),
        nullable=False,
        default=ImportStatus.PENDING,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rows_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_written: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    dataset_version: Mapped[DatasetVersion] = relationship(back_populates="import_jobs")


class HistoricalImport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable archive record for a downloaded source artifact."""

    __tablename__ = "historical_imports"
    __table_args__ = (
        CheckConstraint("byte_size >= 0", name="nonnegative_byte_size"),
        UniqueConstraint("storage_path", "checksum", name="uq_historical_import_path_checksum"),
    )

    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), nullable=False, index=True
    )
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum: Mapped[str] = mapped_column(String(128), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(100))
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    archived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    dataset_version: Mapped[DatasetVersion] = relationship(back_populates="historical_imports")
