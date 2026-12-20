"""Add NWEA aggregate data, aliases, and import batches.

Revision ID: d8e3c1f90a42
Revises: c6f7a2d84b10
Create Date: 2026-08-28 18:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d8e3c1f90a42"
down_revision: str | None = "c6f7a2d84b10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create normalized NWEA aggregate and audit tables."""
    op.create_table(
        "school_aliases",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("alias", sa.String(length=100), nullable=False),
        sa.Column("normalized_alias", sa.String(length=100), nullable=False),
        sa.Column("source", sa.String(length=50), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["school_id"], ["schools.id"], name=op.f("fk_school_aliases_school_id_schools")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_school_aliases")),
        sa.UniqueConstraint("normalized_alias", name=op.f("uq_school_aliases_normalized_alias")),
    )
    op.create_index(op.f("ix_school_aliases_school_id"), "school_aliases", ["school_id"])
    op.create_index("ix_school_aliases_school_id_source", "school_aliases", ["school_id", "source"])

    op.create_table(
        "nwea_import_batches",
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column(
            "season",
            sa.Enum(
                "fall",
                "winter",
                "spring",
                name="nwea_season",
                native_enum=False,
                length=10,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("actor", sa.String(length=150), nullable=False),
        sa.Column("records_new", sa.Integer(), nullable=False),
        sa.Column("records_updated", sa.Integer(), nullable=False),
        sa.Column("records_unchanged", sa.Integer(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_nwea_import_batches")),
    )
    op.create_index(
        "ix_nwea_import_batches_period",
        "nwea_import_batches",
        ["year", "season", "created_at"],
    )

    op.create_table(
        "nwea_aggregates",
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column(
            "season",
            sa.Enum(
                "fall",
                "winter",
                "spring",
                name="nwea_season",
                native_enum=False,
                length=10,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "subject",
            sa.Enum(
                "ela",
                "math",
                name="nwea_subject",
                native_enum=False,
                length=10,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("median_growth", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("percent_meeting_growth", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "average_achievement_percentile", sa.Numeric(precision=5, scale=2), nullable=True
        ),
        sa.Column("import_batch_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "average_achievement_percentile IS NULL OR "
            "(average_achievement_percentile >= 0 AND average_achievement_percentile <= 100)",
            name=op.f("ck_nwea_aggregates_valid_average_achievement_percentile"),
        ),
        sa.CheckConstraint(
            "median_growth IS NULL OR (median_growth >= 0 AND median_growth <= 100)",
            name=op.f("ck_nwea_aggregates_valid_median_growth"),
        ),
        sa.CheckConstraint(
            "percent_meeting_growth IS NULL OR "
            "(percent_meeting_growth >= 0 AND percent_meeting_growth <= 100)",
            name=op.f("ck_nwea_aggregates_valid_percent_meeting_growth"),
        ),
        sa.CheckConstraint(
            "year >= 2000 AND year <= 2100", name=op.f("ck_nwea_aggregates_valid_year")
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["nwea_import_batches.id"],
            name=op.f("fk_nwea_aggregates_import_batch_id_nwea_import_batches"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"], ["schools.id"], name=op.f("fk_nwea_aggregates_school_id_schools")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_nwea_aggregates")),
        sa.UniqueConstraint(
            "school_id",
            "year",
            "season",
            "subject",
            name="uq_nwea_aggregates_school_period_subject",
        ),
    )
    op.create_index(
        op.f("ix_nwea_aggregates_import_batch_id"), "nwea_aggregates", ["import_batch_id"]
    )
    op.create_index(
        "ix_nwea_aggregates_period_subject", "nwea_aggregates", ["year", "season", "subject"]
    )
    op.create_index(op.f("ix_nwea_aggregates_school_id"), "nwea_aggregates", ["school_id"])
    op.create_index(
        "ix_nwea_aggregates_school_period", "nwea_aggregates", ["school_id", "year", "season"]
    )


def downgrade() -> None:
    """Remove NWEA aggregates, batches, and aliases."""
    op.drop_index("ix_nwea_aggregates_school_period", table_name="nwea_aggregates")
    op.drop_index(op.f("ix_nwea_aggregates_school_id"), table_name="nwea_aggregates")
    op.drop_index("ix_nwea_aggregates_period_subject", table_name="nwea_aggregates")
    op.drop_index(op.f("ix_nwea_aggregates_import_batch_id"), table_name="nwea_aggregates")
    op.drop_table("nwea_aggregates")
    op.drop_index("ix_nwea_import_batches_period", table_name="nwea_import_batches")
    op.drop_table("nwea_import_batches")
    op.drop_index("ix_school_aliases_school_id_source", table_name="school_aliases")
    op.drop_index(op.f("ix_school_aliases_school_id"), table_name="school_aliases")
    op.drop_table("school_aliases")
