"""Aggregate-only calculator results, separate from the legacy NWEA paste format."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, UUIDPrimaryKeyMixin


class NWEACalculatorResult(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "nwea_calculator_results"
    __table_args__ = (Index("ix_nwea_calculator_window", "school_year", "season", "district_name"),)

    # Hashing the seven-part logical key also enforces uniqueness for null buildings.
    logical_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    district_name: Mapped[str] = mapped_column(String(255), nullable=False)
    school_year: Mapped[str] = mapped_column(String(9), nullable=False)
    season: Mapped[str] = mapped_column(String(10), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class NWEACalculatorImport(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "nwea_calculator_imports"

    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(10), nullable=False)
    export_type: Mapped[str] = mapped_column(String(20), nullable=False)
    school_year: Mapped[str] = mapped_column(String(9), nullable=False)
    season: Mapped[str] = mapped_column(String(10), nullable=False)
    affected_districts: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)
    actor: Mapped[str] = mapped_column(String(150), nullable=False, default="local-admin")
