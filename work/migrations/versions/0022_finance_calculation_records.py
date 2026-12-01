"""Shared, owner-scoped Finance calculation records and portfolio reports."""

import sqlalchemy as sa
from alembic import op

revision = "0022_finance_calculation_records"
down_revision = "0021_work_job_runner_lease"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "finance_calculation_records",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("analysis_type", sa.String(), nullable=False),
        sa.Column("record_json", sa.JSON(), nullable=False),
        sa.Column("report_markdown", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_finance_calculation_records_username", "finance_calculation_records", ["username"])
    op.create_index("ix_finance_calculation_records_analysis_type", "finance_calculation_records", ["analysis_type"])
    op.create_index("ix_finance_calculation_records_created_at", "finance_calculation_records", ["created_at"])


def downgrade():
    op.drop_table("finance_calculation_records")
