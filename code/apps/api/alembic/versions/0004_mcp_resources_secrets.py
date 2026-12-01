"""mcp resources prompts secrets

Revision ID: 0004_mcp_resources_secrets
Revises: 0003_credits_and_team_plan
Create Date: 2026-11-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_mcp_resources_secrets"
down_revision = "0003_credits_and_team_plan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("mcp_servers"):
        op.create_table(
            "mcp_servers",
            sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("transport", sa.String(16), nullable=False, server_default="stdio"),
            sa.Column("command", sa.Text()),
            sa.Column("url", sa.Text()),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("status", sa.String(32), nullable=False, server_default="disconnected"),
            sa.Column("tools", sa.dialects.postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("resources", sa.dialects.postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("prompts", sa.dialects.postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("secrets_encrypted", sa.Text()),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        )
        op.create_index("ix_mcp_servers_user_id", "mcp_servers", ["user_id"])
    else:
        columns = {c["name"] for c in inspector.get_columns("mcp_servers")}
        if "resources" not in columns:
            op.add_column("mcp_servers", sa.Column("resources", sa.JSON(), nullable=True))
        if "prompts" not in columns:
            op.add_column("mcp_servers", sa.Column("prompts", sa.JSON(), nullable=True))
        if "secrets_encrypted" not in columns:
            op.add_column("mcp_servers", sa.Column("secrets_encrypted", sa.Text(), nullable=True))
    op.execute("UPDATE mcp_servers SET resources = '[]'::json WHERE resources IS NULL")
    op.execute("UPDATE mcp_servers SET prompts = '[]'::json WHERE prompts IS NULL")
    if not sa.inspect(bind).has_table("automations"):
        op.create_table(
            "automations",
            sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("project_id", sa.dialects.postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL")),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("kind", sa.String(32), nullable=False, server_default="rule"),
            sa.Column("trigger", sa.String(32), nullable=False, server_default="manual"),
            sa.Column("prompt", sa.Text(), nullable=False, server_default=""),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        )
    if not sa.inspect(bind).has_table("user_preferences"):
        op.create_table(
            "user_preferences",
            sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("data", sa.dialects.postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
            sa.UniqueConstraint("user_id", name="uq_user_preferences"),
        )


def downgrade() -> None:
    op.drop_column("mcp_servers", "secrets_encrypted")
    op.drop_column("mcp_servers", "prompts")
    op.drop_column("mcp_servers", "resources")
