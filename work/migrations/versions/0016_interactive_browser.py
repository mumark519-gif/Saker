"""Persist isolated interactive browser state and observations."""

import sqlalchemy as sa
from alembic import op

revision = "0016_interactive_browser"
down_revision = "0015_mfa_recovery_codes"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_sessions", sa.Column("runtime_mode", sa.String(), nullable=False, server_default="public_http"))
    op.add_column("work_sessions", sa.Column("browser_state_encrypted", sa.Text(), nullable=True))
    op.add_column("work_sessions", sa.Column("page_json", sa.JSON(), nullable=True))
    op.add_column("work_sessions", sa.Column("screenshot_path", sa.Text(), nullable=True))
    op.create_index("ix_work_sessions_runtime_mode", "work_sessions", ["runtime_mode"])


def downgrade():
    op.drop_index("ix_work_sessions_runtime_mode", table_name="work_sessions")
    op.drop_column("work_sessions", "screenshot_path")
    op.drop_column("work_sessions", "page_json")
    op.drop_column("work_sessions", "browser_state_encrypted")
    op.drop_column("work_sessions", "runtime_mode")
