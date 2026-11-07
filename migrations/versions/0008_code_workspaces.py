"""Durable, project-scoped source workspaces and reviewed multi-file changes."""

import sqlalchemy as sa
from alembic import op

revision = "0008_code_workspaces"
down_revision = "0007_finance_watchlists_alerts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "code_workspaces",
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "code_files",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("code_workspaces.project_id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(500), nullable=False),
        sa.Column("path_key", sa.String(500), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.UniqueConstraint("project_id", "path_key", name="uq_code_file_path"),
    )
    op.create_index("ix_code_files_project_id", "code_files", ["project_id"])
    op.create_table(
        "code_proposals",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("code_workspaces.project_id", ondelete="CASCADE"), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("base_revision", sa.Integer(), nullable=False),
        sa.Column("applied_revision", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("changes_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )
    for column in ("project_id", "username", "status"):
        op.create_index(f"ix_code_proposals_{column}", "code_proposals", [column])


def downgrade():
    op.drop_table("code_proposals")
    op.drop_table("code_files")
    op.drop_table("code_workspaces")
