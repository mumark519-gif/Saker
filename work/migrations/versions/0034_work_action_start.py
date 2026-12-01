"""Record Work action execution start for conservative crash reconciliation."""

import sqlalchemy as sa
from alembic import op

revision = "0034_work_action_start"
down_revision = "0033_finance_retry_schedule"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_actions", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_work_actions_started_at", "work_actions", ["started_at"])


def downgrade():
    op.drop_index("ix_work_actions_started_at", table_name="work_actions")
    op.drop_column("work_actions", "started_at")
