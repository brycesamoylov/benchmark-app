"""Data-driven charter contract and goal definition models."""

import enum
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _enum_values(enum_class: type[enum.Enum]) -> list[str]:
    return [str(member.value) for member in enum_class]


class ComparisonOperator(enum.StrEnum):
    """Supported target comparisons for a goal formula."""

    GREATER_THAN = "gt"
    GREATER_THAN_OR_EQUAL = "gte"
    LESS_THAN = "lt"
    LESS_THAN_OR_EQUAL = "lte"
    EQUAL = "eq"


class ContractStatus(enum.StrEnum):
    """Lifecycle state for a charter contract."""

    DRAFT = "draft"
    ACTIVE = "active"
    EXPIRED = "expired"
    TERMINATED = "terminated"


class Contract(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A charter contract issued by an authorizer."""

    __tablename__ = "contracts"
    __table_args__ = (
        CheckConstraint("expires_on IS NULL OR expires_on >= effective_on", name="valid_dates"),
        Index("ix_contracts_status_dates", "status", "effective_on", "expires_on"),
    )

    contract_number: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    authorizer: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    expires_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[ContractStatus] = mapped_column(
        Enum(
            ContractStatus,
            native_enum=False,
            length=20,
            name="contract_status",
            values_callable=_enum_values,
            create_constraint=True,
        ),
        nullable=False,
        default=ContractStatus.DRAFT,
    )
    notes: Mapped[str | None] = mapped_column(Text)

    goals: Mapped[list["ContractGoal"]] = relationship(back_populates="contract")
    schools: Mapped[list["SchoolContract"]] = relationship(back_populates="contract")


class GoalFormula(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A reusable, versioned formula and target definition."""

    __tablename__ = "goal_formulas"
    __table_args__ = (
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint("retired_on IS NULL OR retired_on >= effective_on", name="valid_dates"),
        UniqueConstraint("name", "version", name="uq_goal_formulas_name_version"),
        Index("ix_goal_formulas_metric_active", "metric_definition_id", "active"),
    )

    metric_definition_id: Mapped[UUID] = mapped_column(
        ForeignKey("metric_definitions.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    expression: Mapped[str] = mapped_column(Text, nullable=False)
    comparison_operator: Mapped[ComparisonOperator] = mapped_column(
        Enum(
            ComparisonOperator,
            native_enum=False,
            length=10,
            name="comparison_operator",
            values_callable=_enum_values,
            create_constraint=True,
        ),
        nullable=False,
    )
    target_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    target_label: Mapped[str | None] = mapped_column(String(255))
    grade_levels: Mapped[list[str] | None] = mapped_column(JSON)
    subjects: Mapped[list[str] | None] = mapped_column(JSON)
    school_types: Mapped[list[str] | None] = mapped_column(JSON)
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    retired_on: Mapped[date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    goals: Mapped[list["ContractGoal"]] = relationship(back_populates="formula")


class ContractGoal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A weighted formula attached to a specific contract."""

    __tablename__ = "contract_goals"
    __table_args__ = (
        CheckConstraint("weight >= 0", name="nonnegative_weight"),
        UniqueConstraint("contract_id", "formula_id", name="uq_contract_goals_contract_formula"),
        Index("ix_contract_goals_contract_sort", "contract_id", "sort_order"),
    )

    contract_id: Mapped[UUID] = mapped_column(ForeignKey("contracts.id"), nullable=False)
    formula_id: Mapped[UUID] = mapped_column(ForeignKey("goal_formulas.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    weight: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False, default=Decimal("1"))
    target_override: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    contract: Mapped[Contract] = relationship(back_populates="goals")
    formula: Mapped[GoalFormula] = relationship(back_populates="goals")


class SchoolContract(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A dated association between a school and a charter contract."""

    __tablename__ = "school_contracts"
    __table_args__ = (
        CheckConstraint("expires_on IS NULL OR expires_on >= effective_on", name="valid_dates"),
        UniqueConstraint(
            "school_id", "contract_id", "effective_on", name="uq_school_contract_effective"
        ),
        Index("ix_school_contracts_school_dates", "school_id", "effective_on", "expires_on"),
    )

    school_id: Mapped[UUID] = mapped_column(ForeignKey("schools.id"), nullable=False)
    contract_id: Mapped[UUID] = mapped_column(ForeignKey("contracts.id"), nullable=False)
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    expires_on: Mapped[date | None] = mapped_column(Date)

    contract: Mapped[Contract] = relationship(back_populates="schools")
