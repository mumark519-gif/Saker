"""Starred tasks stay at the top of the sidebar."""
import sqlalchemy as sa
from alembic import op

revision = "0048_work_job_starred"
down_revision = "0047_user_preferences"
branch_labels = None
depends_on = None


def upgrade():
    fields = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("work_jobs")}
    if "starred" not in fields:
        op.add_column("work_jobs", sa.Column("starred", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("work_jobs", "starred")
