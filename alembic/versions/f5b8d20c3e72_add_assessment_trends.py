"""Add Assessment Trends import lifecycle and raw display support.

Revision ID: f5b8d20c3e72
Revises: e4a7c19b2d61
Create Date: 2026-09-10 17:00:00.000000
"""

from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "f5b8d20c3e72"
down_revision: str | None = "e4a7c19b2d61"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("assessment_results") as batch:
        batch.add_column(sa.Column("source_display_values", sa.JSON()))
    op.create_table(
        "assessment_trend_imports",
        sa.Column("dataset_version_id", sa.Uuid(), nullable=False),
        sa.Column("source_kind", sa.Enum("historical_portfolio", "statewide_district", name="assessment_source_kind", native_enum=False, length=30), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("checksum", sa.String(128), nullable=False),
        sa.Column("school_years", sa.JSON(), nullable=False),
        sa.Column("source_rows", sa.Integer(), nullable=False),
        sa.Column("normalized_records", sa.Integer(), nullable=False),
        sa.Column("portfolio_matched", sa.Integer(), nullable=False),
        sa.Column("portfolio_expected", sa.Integer(), nullable=False),
        sa.Column("statewide_included", sa.Boolean(), nullable=False),
        sa.Column("preview_summary", sa.JSON()),
        sa.Column("actor", sa.String(150), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["dataset_version_id"], ["dataset_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_version_id", name="uq_assessment_trend_import_version"),
    )
    op.create_index("ix_assessment_trend_imports_checksum", "assessment_trend_imports", ["checksum"])
    op.create_index("ix_assessment_trend_imports_dataset_version_id", "assessment_trend_imports", ["dataset_version_id"])
    op.create_index("ix_assessment_trend_import_period", "assessment_trend_imports", ["source_kind", "applied_at"])
    op.create_table(
        "assessment_organization_mappings",
        sa.Column("source_kind", sa.Enum("historical_portfolio", "statewide_district", name="assessment_mapping_source_kind", native_enum=False, length=30), nullable=False),
        sa.Column("source_key", sa.String(300), nullable=False),
        sa.Column("source_name", sa.String(255), nullable=False),
        sa.Column("source_code", sa.String(10)),
        sa.Column("normalized_name", sa.String(255), nullable=False),
        sa.Column("district_id", sa.Uuid()),
        sa.Column("portfolio_school_id", sa.String(150)),
        sa.Column("match_method", sa.String(30), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("manually_confirmed", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["district_id"], ["districts.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_kind", "source_key", name="uq_assessment_org_mapping_source"),
    )
    op.create_index("ix_assessment_organization_mappings_district_id", "assessment_organization_mappings", ["district_id"])
    op.create_index("ix_assessment_organization_mappings_normalized_name", "assessment_organization_mappings", ["normalized_name"])
    op.create_index("ix_assessment_organization_mappings_portfolio_school_id", "assessment_organization_mappings", ["portfolio_school_id"])
    op.create_index("ix_assessment_org_mapping_status", "assessment_organization_mappings", ["source_kind", "status"])


def downgrade() -> None:
    op.drop_table("assessment_organization_mappings")
    op.drop_table("assessment_trend_imports")
    with op.batch_alter_table("assessment_results") as batch:
        batch.drop_column("source_display_values")
