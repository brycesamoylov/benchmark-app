"""Organization, subgroup, and metric reference models."""

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class IntermediateSchoolDistrict(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A Michigan intermediate school district (ISD)."""

    __tablename__ = "intermediate_school_districts"

    isd_code: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    nces_id: Mapped[str | None] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    districts: Mapped[list["District"]] = relationship(back_populates="isd")


class District(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A Michigan local, charter, or intermediate school district."""

    __tablename__ = "districts"
    __table_args__ = (Index("ix_districts_isd_id_active", "isd_id", "active"),)

    isd_id: Mapped[UUID] = mapped_column(
        ForeignKey("intermediate_school_districts.id"), nullable=False, index=True
    )
    district_code: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    nces_id: Mapped[str | None] = mapped_column(String(20))
    district_type: Mapped[str | None] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    isd: Mapped[IntermediateSchoolDistrict] = relationship(back_populates="districts")
    schools: Mapped[list["School"]] = relationship(back_populates="district")


class School(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A school and its current directory attributes."""

    __tablename__ = "schools"
    __table_args__ = (
        CheckConstraint(
            "closed_on IS NULL OR opened_on IS NULL OR closed_on >= opened_on",
            name="valid_dates",
        ),
        Index("ix_schools_district_id_active", "district_id", "active"),
        UniqueConstraint("district_id", "school_code", name="uq_schools_district_school_code"),
        UniqueConstraint("district_id", "name", name="uq_schools_district_name"),
    )

    district_id: Mapped[UUID] = mapped_column(ForeignKey("districts.id"), nullable=False)
    school_code: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    nces_id: Mapped[str | None] = mapped_column(String(20))
    school_type: Mapped[str | None] = mapped_column(String(100))
    charter_authorizer: Mapped[str | None] = mapped_column(String(255))
    grade_levels: Mapped[list[str] | None] = mapped_column(JSON)
    address_line_1: Mapped[str | None] = mapped_column(String(255))
    address_line_2: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(2), default="MI")
    postal_code: Mapped[str | None] = mapped_column(String(10))
    opened_on: Mapped[date | None] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    district: Mapped[District] = relationship(back_populates="schools")


class StudentGroup(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A normalized demographic or reporting subgroup."""

    __tablename__ = "student_groups"

    code: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    source_mappings: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class MetricDefinition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Runtime dictionary entry for a normalized or calculated metric."""

    __tablename__ = "metric_definitions"

    metric_name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    formula: Mapped[str | None] = mapped_column(Text)
    source_dataset: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    calculation_method: Mapped[str | None] = mapped_column(String(255))
    unit: Mapped[str | None] = mapped_column(String(50))
    grade_levels: Mapped[list[str] | None] = mapped_column(JSON)
    subject: Mapped[str | None] = mapped_column(String(100), index=True)
    validation_method: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
