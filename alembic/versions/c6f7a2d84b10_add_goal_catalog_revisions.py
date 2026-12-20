"""Add versioned goal catalog revisions.

Revision ID: c6f7a2d84b10
Revises: b7e1d4a9c203
Create Date: 2026-08-28 17:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c6f7a2d84b10"
down_revision: str | None = "b7e1d4a9c203"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create immutable draft/published goal revision storage."""
    op.create_table(
        "goal_catalog_revisions",
        sa.Column("dataset_version_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                "published",
                "superseded",
                name="goal_revision_status",
                native_enum=False,
                length=20,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(length=150), nullable=False),
        sa.Column("source_revision", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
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
            ["dataset_version_id"],
            ["dataset_versions.id"],
            name=op.f("fk_goal_catalog_revisions_dataset_version_id_dataset_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_goal_catalog_revisions")),
        sa.UniqueConstraint(
            "dataset_version_id",
            "revision",
            name="uq_goal_catalog_revisions_version_revision",
        ),
    )
    op.create_index(
        op.f("ix_goal_catalog_revisions_dataset_version_id"),
        "goal_catalog_revisions",
        ["dataset_version_id"],
        unique=False,
    )
    op.create_index(
        "ix_goal_catalog_revisions_version_status",
        "goal_catalog_revisions",
        ["dataset_version_id", "status", "revision"],
        unique=False,
    )


def downgrade() -> None:
    """Remove goal revision storage."""
    op.drop_index("ix_goal_catalog_revisions_version_status", table_name="goal_catalog_revisions")
    op.drop_index(
        op.f("ix_goal_catalog_revisions_dataset_version_id"),
        table_name="goal_catalog_revisions",
    )
    op.drop_table("goal_catalog_revisions")
