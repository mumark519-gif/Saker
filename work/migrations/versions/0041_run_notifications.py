"""Extend the shared inbox with historical Work Run references."""
import sqlalchemy as sa
from alembic import op

revision = "0041_run_notifications"
down_revision = "0040_work_notifications"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("notifications") as batch:
        batch.alter_column("mission_id", existing_type=sa.String(32), nullable=True)
        batch.add_column(sa.Column("work_job_id", sa.String(64), nullable=True))


def downgrade():
    # Old schema cannot represent standalone Run notices. Do not erase history.
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM notifications WHERE mission_id IS NULL OR work_job_id IS NOT NULL")).scalar():
        raise RuntimeError("Run notifications exist; preserve/export their history before downgrading.")
    with op.batch_alter_table("notifications") as batch:
        batch.drop_column("work_job_id")
        batch.alter_column("mission_id", existing_type=sa.String(32), nullable=False)
