"""Finite recurring schedules for canonical Work Missions."""

import sqlalchemy as sa
from alembic import op

revision = "0024_work_mission_schedule"
down_revision = "0023_work_missions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_missions", sa.Column("schedule_cron", sa.String(120), nullable=True))
    op.add_column("work_missions", sa.Column("next_run_at", sa.DateTime(), nullable=True))
    op.add_column("work_missions", sa.Column("last_run_at", sa.DateTime(), nullable=True))
    op.create_index("ix_work_missions_next_run_at", "work_missions", ["next_run_at"])


def downgrade():
    op.drop_index("ix_work_missions_next_run_at", table_name="work_missions")
    op.drop_column("work_missions", "last_run_at")
    op.drop_column("work_missions", "next_run_at")
    op.drop_column("work_missions", "schedule_cron")
