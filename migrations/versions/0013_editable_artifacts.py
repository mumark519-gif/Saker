"""Durable editable artifacts with immutable version history."""

import sqlalchemy as sa
from alembic import op

revision = "0013_editable_artifacts"
down_revision = "0012_connector_actions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "editable_artifacts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False, server_default="document"),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    for column in ("username", "project_id", "kind", "created_at"):
        op.create_index(f"ix_editable_artifacts_{column}", "editable_artifacts", [column])
    op.create_table(
        "editable_artifact_versions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "artifact_id",
            sa.String(),
            sa.ForeignKey("editable_artifacts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("artifact_id", "version", name="uq_editable_artifact_version"),
    )
    for column in ("artifact_id", "username", "created_at"):
        op.create_index(
            f"ix_editable_artifact_versions_{column}",
            "editable_artifact_versions",
            [column],
        )


def downgrade():
    op.drop_table("editable_artifact_versions")
    op.drop_table("editable_artifacts")
