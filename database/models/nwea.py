"""Persist school aliases and school-level NWEA aggregate imports."""

import enum
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _enum_values(enum_class: type[enum.Enum]) -> list[str]:
    return [str(member.value) for member in enum_class]


class NWEASeason(enum.StrEnum):
    """Supported NWEA periods, represented by their ending season."""

    FALL = "fall"
    WINTER = "winter"
    SPRING = "spring"


class NWEASubject(enum.StrEnum):
    """Supported school-level NWEA subjects."""

    ELA = "ela"
    MATH = "math"


class SchoolAlias(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An exact normalized external alias that resolves to one Benchmark school."""

    __tablename__ = "school_aliases"
    __table_args__ = (Index("ix_school_aliases_school_id_source", "school_id", "source"),)

    school_id: Mapped[UUID] = mapped_column(ForeignKey("schools.id"), nullable=False, index=True)
    alias: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="nwea")


class NWEAImportBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit summary for one atomic NWEA paste operation."""

    __tablename__ = "nwea_import_batches"
    __table_args__ = (Index("ix_nwea_import_batches_period", "year", "season", "created_at"),)

    year: Mapped[int] = mapped_column(Integer, nullable=False)
    season: Mapped[NWEASeason] = mapped_column(
        Enum(
            NWEASeason,
            native_enum=False,
            length=10,
            name="nwea_season",
            values_callable=_enum_values,
            create_constraint=True,
        ),
        nullable=False,
    )
    actor: Mapped[str] = mapped_column(String(150), nullable=False, default="local-admin")
    records_new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NWEAAggregate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One school/period/subject row of already-aggregated NWEA results."""

    __tablename__ = "nwea_aggregates"
    __table_args__ = (
        UniqueConstraint(
            "school_id",
            "year",
            "season",
            "subject",
            name="uq_nwea_aggregates_school_period_subject",
        ),
        CheckConstraint("year >= 2000 AND year <= 2100", name="valid_year"),
        CheckConstraint(
            "median_growth IS NULL OR (median_growth >= 0 AND median_growth <= 100)",
            name="valid_median_growth",
        ),
        CheckConstraint(
            "percent_meeting_growth IS NULL OR "
            "(percent_meeting_growth >= 0 AND percent_meeting_growth <= 100)",
            name="valid_percent_meeting_growth",
        ),
        CheckConstraint(
            "average_achievement_percentile IS NULL OR "
            "(average_achievement_percentile >= 0 AND average_achievement_percentile <= 100)",
            name="valid_average_achievement_percentile",
        ),
        Index("ix_nwea_aggregates_period_subject", "year", "season", "subject"),
        Index("ix_nwea_aggregates_school_period", "school_id", "year", "season"),
    )

    school_id: Mapped[UUID] = mapped_column(ForeignKey("schools.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    season: Mapped[NWEASeason] = mapped_column(
        Enum(
            NWEASeason,
            native_enum=False,
            length=10,
            name="nwea_season",
            values_callable=_enum_values,
            create_constraint=True,
        ),
        nullable=False,
    )
    subject: Mapped[NWEASubject] = mapped_column(
        Enum(
            NWEASubject,
            native_enum=False,
            length=10,
            name="nwea_subject",
            values_callable=_enum_values,
            create_constraint=True,
        ),
        nullable=False,
    )
    median_growth: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    percent_meeting_growth: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    average_achievement_percentile: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    import_batch_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("nwea_import_batches.id"), index=True
    )
