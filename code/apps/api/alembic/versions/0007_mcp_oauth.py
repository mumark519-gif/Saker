"""mcp oauth sign-in

Revision ID: 0007_mcp_oauth
Revises: 0006_user_provider_keys
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_mcp_oauth"
down_revision = "0006_user_provider_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("mcp_servers")}
    if "oauth_encrypted" not in columns:
        op.add_column("mcp_servers", sa.Column("oauth_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("mcp_servers", "oauth_encrypted")
