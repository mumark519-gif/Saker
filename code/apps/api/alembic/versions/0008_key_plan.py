"""key (bring your own key) plan

Revision ID: 0008_key_plan
Revises: 0007_mcp_oauth
Create Date: 2026-12-04
"""

from __future__ import annotations

from alembic import op

revision = "0008_key_plan"
down_revision = "0007_mcp_oauth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE plantiers ADD VALUE IF NOT EXISTS 'key'")


def downgrade() -> None:
    # Postgres can't drop an enum value; move anyone on it back to Free instead.
    op.execute("UPDATE users SET plan = 'free' WHERE plan = 'key'")
    op.execute("UPDATE subscriptions SET plan = 'free' WHERE plan = 'key'")
