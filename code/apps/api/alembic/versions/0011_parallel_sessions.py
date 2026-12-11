"""parallel sessions: a project can be a copy of another, on its own branch

Revision ID: 0011_parallel_sessions
Revises: 0010_conversation_share
Create Date: 2026-12-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_parallel_sessions"
down_revision = "0010_conversation_share"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("parent_project_id", sa.Uuid(), nullable=True))
    op.create_index("ix_projects_parent_project_id", "projects", ["parent_project_id"])


def downgrade() -> None:
    op.drop_index("ix_projects_parent_project_id", table_name="projects")
    op.drop_column("projects", "parent_project_id")
