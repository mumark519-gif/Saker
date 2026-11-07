"""Durable Work sessions and reusable agent definitions."""

import sqlalchemy as sa
from alembic import op

revision = "0009_work_and_agent_definitions"
down_revision = "0008_code_workspaces"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("agent_definitions"):
        # Older development bootstraps created an incompatible prototype table
        # before Alembic reached this revision. Replace only the exact known
        # legacy shape when it is empty; never discard user-created agents.
        legacy_columns = {column["name"] for column in inspector.get_columns("agent_definitions")}
        expected_legacy = {"id", "username", "name", "instructions", "model", "tools",
                           "config", "enabled", "created_at", "updated_at"}
        if legacy_columns != expected_legacy or bind.execute(
            sa.text("SELECT 1 FROM agent_definitions LIMIT 1")
        ).first() is not None:
            raise RuntimeError("Existing agent_definitions data/schema needs explicit migration review")
        op.drop_table("agent_definitions")
    op.create_table(
        "work_sessions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("current_url", sa.Text(), nullable=False),
        sa.Column("title", sa.String(), nullable=False, server_default=""),
        sa.Column("text_excerpt", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    for column in ("username", "project_id", "created_at"):
        op.create_index(f"ix_work_sessions_{column}", "work_sessions", [column])
    op.create_table(
        "work_actions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("session_id", sa.String(), sa.ForeignKey("work_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("action_type", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="completed"),
        sa.Column("target_url", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    for column in ("session_id", "username", "action_type", "status", "created_at"):
        op.create_index(f"ix_work_actions_{column}", "work_actions", [column])
    op.create_table(
        "agent_definitions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("model_mode", sa.String(), nullable=False, server_default="auto"),
        sa.Column("tools_json", sa.JSON(), nullable=False),
        sa.Column("knowledge_json", sa.JSON(), nullable=False),
        sa.Column("approval_required", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    for column in ("username", "project_id", "created_at"):
        op.create_index(f"ix_agent_definitions_{column}", "agent_definitions", [column])


def downgrade():
    op.drop_table("agent_definitions")
    op.drop_table("work_actions")
    op.drop_table("work_sessions")
