"""Store a durable display title for Work jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0020_work_job_title"
down_revision = "0019_social_identity_link"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_jobs", sa.Column("title", sa.String(200), nullable=False, server_default=""))
    op.execute("UPDATE work_jobs SET title = substr(goal, 1, 160) WHERE title = ''")


def downgrade():
    op.drop_column("work_jobs", "title")
