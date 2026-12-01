"""Persist bounded provider-quota retry scheduling for durable tasks."""

import sqlalchemy as sa
from alembic import op

revision = "0033_finance_retry_schedule"
down_revision = "0032_skill_installations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("agent_tasks", sa.Column("retry_after", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_tasks", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.create_index("ix_agent_tasks_retry_after", "agent_tasks", ["retry_after"])


def downgrade():
    op.drop_index("ix_agent_tasks_retry_after", table_name="agent_tasks")
    op.drop_column("agent_tasks", "retry_count")
    op.drop_column("agent_tasks", "retry_after")
