"""align academic facts with K-12 export

Revision ID: b7e1d4a9c203
Revises: 91db39df97ac
Create Date: 2026-08-10 18:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e1d4a9c203"
down_revision: str | Sequence[str] | None = "91db39df97ac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FACT_TABLES = (
    "assessment_results",
    "attendance",
    "graduation",
    "dropout",
    "enrollment",
    "demographics",
    "finance",
    "staff",
    "teacher_counts",
    "coursework",
    "college_readiness",
    "school_index",
    "cte",
    "dual_enrollment",
    "discipline",
)


def upgrade() -> None:
    """Add lossless K-12 measures and per-field source statuses."""
    with op.batch_alter_table("schools") as batch_op:
        batch_op.drop_constraint("uq_schools_school_code", type_="unique")
        batch_op.create_unique_constraint(
            "uq_schools_district_school_code", ["district_id", "school_code"]
        )

    for table_name in FACT_TABLES:
        op.add_column(table_name, sa.Column("source_value_statuses", sa.JSON(), nullable=True))
        op.add_column(table_name, sa.Column("reporting_scope", sa.String(length=20)))
        op.add_column(table_name, sa.Column("source_entity_type", sa.String(length=100)))
        op.create_index(
            op.f(f"ix_{table_name}_reporting_scope"),
            table_name,
            ["reporting_scope"],
        )

    op.add_column("assessment_results", sa.Column("proficient_count", sa.Integer()))
    op.add_column(
        "attendance",
        sa.Column("chronically_absent_attendance_rate", sa.Numeric(precision=7, scale=4)),
    )
    op.add_column("attendance", sa.Column("not_chronically_absent_count", sa.Integer()))
    op.add_column(
        "attendance",
        sa.Column("not_chronically_absent_rate", sa.Numeric(precision=7, scale=4)),
    )
    op.add_column(
        "attendance",
        sa.Column("not_chronically_absent_attendance_rate", sa.Numeric(precision=7, scale=4)),
    )
    op.add_column("graduation", sa.Column("off_track_continuing_count", sa.Integer()))
    op.add_column("graduation", sa.Column("other_completer_count", sa.Integer()))
    op.add_column(
        "demographics",
        sa.Column("economically_disadvantaged_rate", sa.Numeric(precision=7, scale=4)),
    )


def downgrade() -> None:
    """Remove the K-12-specific fact extensions."""
    op.drop_column("demographics", "economically_disadvantaged_rate")
    op.drop_column("graduation", "other_completer_count")
    op.drop_column("graduation", "off_track_continuing_count")
    op.drop_column("attendance", "not_chronically_absent_attendance_rate")
    op.drop_column("attendance", "not_chronically_absent_rate")
    op.drop_column("attendance", "not_chronically_absent_count")
    op.drop_column("attendance", "chronically_absent_attendance_rate")
    op.drop_column("assessment_results", "proficient_count")

    for table_name in reversed(FACT_TABLES):
        op.drop_index(op.f(f"ix_{table_name}_reporting_scope"), table_name=table_name)
        op.drop_column(table_name, "source_entity_type")
        op.drop_column(table_name, "reporting_scope")
        op.drop_column(table_name, "source_value_statuses")

    with op.batch_alter_table("schools") as batch_op:
        batch_op.drop_constraint("uq_schools_district_school_code", type_="unique")
        batch_op.create_unique_constraint("uq_schools_school_code", ["school_code"])
