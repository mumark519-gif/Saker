"""Projects, durable agent tasks, schedules, auth security and billing events."""

import sqlalchemy as sa
from alembic import op

revision = "0003_platform_completion"
down_revision = "0002_document_storage"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_verified", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("mfa_required", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("chats", sa.Column("project_id", sa.String(), nullable=True))
    op.create_index("ix_chats_project_id", "chats", ["project_id"])
    op.create_table(
        "projects",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("context_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("ix_projects_username", "projects", ["username"])
    op.create_index("ix_projects_created_at", "projects", ["created_at"])
    op.create_table(
        "project_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False, server_default="editor"),
    )
    op.create_index("ix_project_members_project_id", "project_members", ["project_id"])
    op.create_index("ix_project_members_username", "project_members", ["username"])
    op.create_table(
        "agent_tasks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id")),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="queued"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("input_json", sa.JSON(), nullable=False),
        sa.Column("output_json", sa.JSON()),
        sa.Column("error", sa.Text()),
        sa.Column("approval_required", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    for col in ["username", "project_id", "status", "created_at"]:
        op.create_index(f"ix_agent_tasks_{col}", "agent_tasks", [col])
    op.create_table(
        "agent_task_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.String(), sa.ForeignKey("agent_tasks.id"), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime()),
    )
    for col in ["task_id", "username", "created_at"]:
        op.create_index(f"ix_agent_task_events_{col}", "agent_task_events", [col])
    op.create_table(
        "scheduled_tasks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id")),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("cron", sa.String(), nullable=False),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("next_run_at", sa.DateTime()),
        sa.Column("last_run_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime()),
    )
    for col in ["username", "project_id", "next_run_at"]:
        op.create_index(f"ix_scheduled_tasks_{col}", "scheduled_tasks", [col])
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("user_agent", sa.Text()),
        sa.Column("ip_address", sa.String()),
        sa.Column("revoked", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime()),
    )
    for col in ["username", "revoked", "expires_at"]:
        op.create_index(f"ix_auth_sessions_{col}", "auth_sessions", [col])
    op.create_table(
        "verification_tokens",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("purpose", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime()),
    )
    for col in ["username", "token_hash", "purpose", "expires_at"]:
        op.create_index(f"ix_verification_tokens_{col}", "verification_tokens", [col], unique=(col == "token_hash"))
    op.create_table(
        "mfa_credentials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("secret_encrypted", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_index("ix_mfa_credentials_username", "mfa_credentials", ["username"], unique=True)
    op.create_table(
        "webhook_events",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_index("ix_webhook_events_provider", "webhook_events", ["provider"])
    op.create_index("ix_webhook_events_event_id", "webhook_events", ["event_id"], unique=True)


def downgrade():
    for t in [
        "webhook_events",
        "mfa_credentials",
        "verification_tokens",
        "auth_sessions",
        "scheduled_tasks",
        "agent_task_events",
        "agent_tasks",
        "project_members",
        "projects",
    ]:
        op.drop_table(t)
    op.drop_index("ix_chats_project_id", table_name="chats")
    op.drop_column("chats", "project_id")
    op.drop_column("users", "mfa_required")
    op.drop_column("users", "email_verified")
