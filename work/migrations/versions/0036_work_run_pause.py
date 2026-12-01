"""Persist cooperative pause requests on canonical Work Runs."""
import sqlalchemy as sa
from alembic import op

revision = "0036_work_run_pause"
down_revision = "0035_encrypt_work_form_fields"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_jobs", sa.Column("pause_requested", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("work_jobs", "pause_requested")
