"""Finite verified coding job state and durable action ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0018_work_kernel_v1"
down_revision = "0017_social_login"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_jobs", sa.Column("kind", sa.String(), nullable=False, server_default="general"))
    op.add_column("work_jobs", sa.Column("permissions_json", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("work_jobs", sa.Column("budget_json", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("work_jobs", sa.Column("consumed_json", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("work_jobs", sa.Column("criterion_json", sa.JSON(), nullable=True))
    op.add_column("work_jobs", sa.Column("repair_cycles", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("work_jobs", sa.Column("proof_json", sa.JSON(), nullable=True))
    op.create_index("ix_work_jobs_kind", "work_jobs", ["kind"])
    op.create_table(
        "work_execution_actions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("job_id", sa.String(), sa.ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("action_type", sa.String(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="planned"),
        sa.Column("input_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("verification_ref", sa.String(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("job_id", "idempotency_key", name="uq_work_execution_action_key"),
    )
    for column in ("job_id", "username", "action_type", "status"):
        op.create_index(f"ix_work_execution_actions_{column}", "work_execution_actions", [column])


def downgrade():
    op.drop_table("work_execution_actions")
    op.drop_index("ix_work_jobs_kind", table_name="work_jobs")
    for column in (
        "proof_json", "repair_cycles", "criterion_json", "consumed_json", "budget_json",
        "permissions_json", "kind",
    ):
        op.drop_column("work_jobs", column)
