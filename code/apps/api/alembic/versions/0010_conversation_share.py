"""share a chat as a read-only link

Revision ID: 0010_conversation_share
Revises: 0009_project_local_path
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_conversation_share"
down_revision = "0009_project_local_path"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("share_token", sa.String(length=64), nullable=True))
    op.create_index("ix_conversations_share_token", "conversations", ["share_token"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_conversations_share_token", table_name="conversations")
    op.drop_column("conversations", "share_token")
