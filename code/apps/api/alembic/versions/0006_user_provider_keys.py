"""Bring-your-own model provider keys.

Revision ID: 0006_user_provider_keys
Revises: 0005_enterprise_organizations
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_user_provider_keys"
down_revision = "0005_enterprise_organizations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_provider_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("key_encrypted", sa.Text(), nullable=False),
        sa.Column("last4", sa.String(8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "provider", name="uq_user_provider_key"),
    )
    op.create_index("ix_user_provider_keys_user_id", "user_provider_keys", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_provider_keys_user_id", table_name="user_provider_keys")
    op.drop_table("user_provider_keys")
