"""Durable connector actions with approval and execution history."""

import sqlalchemy as sa
from alembic import op

revision = "0012_connector_actions"
down_revision = "0011_knowledge_library"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "connector_actions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("connector_id", sa.String(), nullable=False),
        sa.Column("operation", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending_approval"),
        sa.Column("parameters_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    for column in ("username", "connector_id", "operation", "status", "created_at"):
        op.create_index(f"ix_connector_actions_{column}", "connector_actions", [column])


def downgrade():
    op.drop_table("connector_actions")
