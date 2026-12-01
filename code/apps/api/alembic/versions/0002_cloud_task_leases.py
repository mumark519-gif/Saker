"""cloud task leases and pause

Revision ID: 0002_cloud_task_leases
Revises: 0001_initial
Create Date: 2026-11-13
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_cloud_task_leases"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE agenttaskstatus ADD VALUE IF NOT EXISTS 'paused'")
    op.add_column(
        "agent_tasks",
        sa.Column("pause_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("agent_tasks", sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("agent_tasks", sa.Column("worker_id", sa.String(length=120), nullable=True))
    op.add_column("agent_tasks", sa.Column("lease_owner", sa.String(length=64), nullable=True))
    op.add_column("agent_tasks", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_tasks", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_tasks", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_tasks", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "agent_tasks",
        sa.Column("cloud", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index("ix_agent_tasks_status_created", "agent_tasks", ["status", "created_at"])
    op.create_index("ix_agent_tasks_lease_expires", "agent_tasks", ["lease_expires_at"])


def downgrade() -> None:
    op.drop_index("ix_agent_tasks_lease_expires", table_name="agent_tasks")
    op.drop_index("ix_agent_tasks_status_created", table_name="agent_tasks")
    op.drop_column("agent_tasks", "cloud")
    op.drop_column("agent_tasks", "finished_at")
    op.drop_column("agent_tasks", "started_at")
    op.drop_column("agent_tasks", "heartbeat_at")
    op.drop_column("agent_tasks", "lease_expires_at")
    op.drop_column("agent_tasks", "lease_owner")
    op.drop_column("agent_tasks", "worker_id")
    op.drop_column("agent_tasks", "attempt")
    op.drop_column("agent_tasks", "pause_requested")
