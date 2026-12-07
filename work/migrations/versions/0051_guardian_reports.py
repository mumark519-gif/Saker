"""Guardians send a weekly report: remember when the last one went out."""
import sqlalchemy as sa
from alembic import op

revision = "0051_guardian_reports"
down_revision = "0050_guardians"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("care_plans")}
    if "last_report_at" not in columns:
        with op.batch_alter_table("care_plans") as batch:
            batch.add_column(sa.Column("last_report_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    with op.batch_alter_table("care_plans") as batch:
        batch.drop_column("last_report_at")
