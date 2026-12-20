"""School Index import lifecycle metadata."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SchoolIndexImport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One immutable statewide School Index workbook import."""

    __tablename__ = "school_index_imports"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", name="uq_school_index_import_dataset_version"),
        Index("ix_school_index_import_period", "school_year", "applied_at"),
    )

    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), nullable=False, index=True
    )
    school_year: Mapped[str] = mapped_column(String(9), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    statewide_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    portfolio_matched: Mapped[int] = mapped_column(Integer, nullable=False)
    portfolio_expected: Mapped[int] = mapped_column(Integer, nullable=False)
    closed_portfolio_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    actor: Mapped[str] = mapped_column(String(150), nullable=False, default="local-admin")
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
