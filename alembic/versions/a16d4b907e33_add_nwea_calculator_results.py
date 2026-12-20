"""Add aggregate calculator result snapshots and import audit history.

Revision ID: a16d4b907e33
Revises: f5b8d20c3e72
"""

import sqlalchemy as sa
from alembic import op

revision = "a16d4b907e33"
down_revision = "f5b8d20c3e72"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "nwea_calculator_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("logical_key", sa.String(64), nullable=False),
        sa.Column("district_name", sa.String(255), nullable=False),
        sa.Column("school_year", sa.String(9), nullable=False),
        sa.Column("season", sa.String(10), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("logical_key", name="uq_nwea_calculator_results_logical_key"),
    )
    op.create_index("ix_nwea_calculator_window", "nwea_calculator_results", ["school_year", "season", "district_name"])
    op.create_table(
        "nwea_calculator_imports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.String(10), nullable=False),
        sa.Column("export_type", sa.String(20), nullable=False),
        sa.Column("school_year", sa.String(9), nullable=False),
        sa.Column("season", sa.String(10), nullable=False),
        sa.Column("affected_districts", sa.JSON(), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("actor", sa.String(150), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    op.drop_table("nwea_calculator_imports")
    op.drop_index("ix_nwea_calculator_window", table_name="nwea_calculator_results")
    op.drop_table("nwea_calculator_results")
