"""Add statewide building-level School Index imports.

Revision ID: e4a7c19b2d61
Revises: d8e3c1f90a42
Create Date: 2026-09-08 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "e4a7c19b2d61"
down_revision: str | None = "d8e3c1f90a42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCORES = (
    "overall_index",
    "growth_index",
    "proficiency_index",
    "graduation_index",
    "el_progress_index",
    "school_quality_index",
    "subject_participation_index",
    "el_participation_index",
)


def upgrade() -> None:
    """Replace the unused component placeholder and add import history."""
    bind = op.get_bind()
    if not context.is_offline_mode() and bind.execute(sa.text("SELECT COUNT(*) FROM school_index")).scalar_one():
        raise RuntimeError("The legacy school_index placeholder must be empty before migration")

    op.drop_index("ix_school_index_lookup", table_name="school_index")
    with op.batch_alter_table("school_index") as batch:
        batch.drop_column("component")
        batch.drop_column("score")
        batch.drop_column("statewide_percentile")
        batch.drop_column("identification_status")
        batch.add_column(sa.Column("building_name", sa.String(length=255), nullable=False))
        batch.add_column(sa.Column("district_name", sa.String(length=255), nullable=False))
        batch.add_column(sa.Column("isd_name", sa.String(length=255), nullable=False))
        batch.add_column(sa.Column("charter_authorizer", sa.String(length=255)))
        batch.add_column(sa.Column("charter_management", sa.String(length=255)))
        batch.add_column(sa.Column("actual_grade_list", sa.String(length=255)))
        batch.add_column(sa.Column("educational_settings", sa.String(length=500)))
        batch.add_column(sa.Column("school_emphasis", sa.String(length=100)))
        batch.add_column(sa.Column("school_status", sa.String(length=50), nullable=False))
        batch.add_column(sa.Column("close_date", sa.Date()))
        for column in _SCORES:
            batch.add_column(sa.Column(column, sa.Numeric(precision=7, scale=2)))
            batch.create_check_constraint(
                f"valid_{column}",
                f"{column} IS NULL OR ({column} >= 0 AND {column} <= 100)",
            )
        batch.add_column(sa.Column("support_category_name", sa.String(length=100), nullable=False))
        batch.add_column(sa.Column("support_category_reason", sa.Text()))
        batch.add_column(sa.Column("support_category_subgroup_list", sa.Text()))
        batch.add_column(sa.Column("support_category_new_or_repeated", sa.String(length=50)))
        batch.add_column(sa.Column("source_metadata", sa.JSON()))
    op.create_index(
        "ix_school_index_lookup",
        "school_index",
        ["school_year", "district_code", "school_code"],
    )
    op.create_index(
        "ix_school_index_search", "school_index", ["school_year", "building_name"]
    )

    op.create_table(
        "school_index_imports",
        sa.Column("dataset_version_id", sa.Uuid(), nullable=False),
        sa.Column("school_year", sa.String(length=9), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("checksum", sa.String(length=128), nullable=False),
        sa.Column("statewide_rows", sa.Integer(), nullable=False),
        sa.Column("portfolio_matched", sa.Integer(), nullable=False),
        sa.Column("portfolio_expected", sa.Integer(), nullable=False),
        sa.Column("closed_portfolio_rows", sa.Integer(), nullable=False),
        sa.Column("actor", sa.String(length=150), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"],
            ["dataset_versions.id"],
            name=op.f("fk_school_index_imports_dataset_version_id_dataset_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_school_index_imports")),
        sa.UniqueConstraint(
            "dataset_version_id", name="uq_school_index_import_dataset_version"
        ),
    )
    op.create_index(
        op.f("ix_school_index_imports_checksum"), "school_index_imports", ["checksum"]
    )
    op.create_index(
        op.f("ix_school_index_imports_dataset_version_id"),
        "school_index_imports",
        ["dataset_version_id"],
    )
    op.create_index(
        "ix_school_index_import_period",
        "school_index_imports",
        ["school_year", "applied_at"],
    )
    op.create_index(
        op.f("ix_school_index_imports_school_year"),
        "school_index_imports",
        ["school_year"],
    )


def downgrade() -> None:
    """Restore the original unused component-shaped placeholder."""
    op.drop_index(op.f("ix_school_index_imports_school_year"), table_name="school_index_imports")
    op.drop_index("ix_school_index_import_period", table_name="school_index_imports")
    op.drop_index(
        op.f("ix_school_index_imports_dataset_version_id"), table_name="school_index_imports"
    )
    op.drop_index(op.f("ix_school_index_imports_checksum"), table_name="school_index_imports")
    op.drop_table("school_index_imports")
    op.drop_index("ix_school_index_search", table_name="school_index")
    op.drop_index("ix_school_index_lookup", table_name="school_index")
    if not context.is_offline_mode() and op.get_bind().execute(sa.text("SELECT COUNT(*) FROM school_index")).scalar_one():
        raise RuntimeError("Cannot downgrade populated School Index data")
    with op.batch_alter_table("school_index") as batch:
        for column in _SCORES:
            batch.drop_constraint(f"valid_{column}", type_="check")
            batch.drop_column(column)
        for column in (
            "building_name",
            "district_name",
            "isd_name",
            "charter_authorizer",
            "charter_management",
            "actual_grade_list",
            "educational_settings",
            "school_emphasis",
            "school_status",
            "close_date",
            "support_category_name",
            "support_category_reason",
            "support_category_subgroup_list",
            "support_category_new_or_repeated",
            "source_metadata",
        ):
            batch.drop_column(column)
        batch.add_column(sa.Column("component", sa.String(length=150), nullable=False))
        batch.add_column(sa.Column("score", sa.Numeric(precision=12, scale=4)))
        batch.add_column(sa.Column("statewide_percentile", sa.Numeric(precision=7, scale=4)))
        batch.add_column(sa.Column("identification_status", sa.String(length=100)))
    op.create_index(
        "ix_school_index_lookup", "school_index", ["school_id", "school_year", "component"]
    )
