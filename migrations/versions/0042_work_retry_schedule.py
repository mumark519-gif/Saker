"""Persist provider retry eligibility on the canonical Work queue."""
import sqlalchemy as sa
from alembic import op

revision = "0042_work_retry_schedule"
down_revision = "0041_run_notifications"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_jobs", sa.Column("retry_after", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_work_jobs_retry_after", "work_jobs", ["retry_after"])


def downgrade():
    # Older workers would immediately pick up these queued Runs.
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM work_jobs WHERE retry_after IS NOT NULL")).scalar():
        raise RuntimeError("Work retries are scheduled; cancel or finish them before downgrading.")
    op.drop_index("ix_work_jobs_retry_after", table_name="work_jobs")
    op.drop_column("work_jobs", "retry_after")
