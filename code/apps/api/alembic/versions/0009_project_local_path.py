"""projects on the person's own computer (Saker Connect)

Revision ID: 0009_project_local_path
Revises: 0008_key_plan
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_project_local_path"
down_revision = "0008_key_plan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("local_path", sa.String(length=1000), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "local_path")
