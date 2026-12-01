"""Add a renewable, fenced runner lease to durable Work jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0021_work_job_runner_lease"
down_revision = "0020_work_job_title"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_jobs", sa.Column("runner_token", sa.String(64), nullable=True))
    op.add_column("work_jobs", sa.Column("runner_generation", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("work_jobs", sa.Column("runner_lease_expires_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("work_jobs", "runner_lease_expires_at")
    op.drop_column("work_jobs", "runner_generation")
    op.drop_column("work_jobs", "runner_token")
