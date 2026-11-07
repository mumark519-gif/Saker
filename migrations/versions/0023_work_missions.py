"""Mission objectives and idempotent links to canonical Work jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0023_work_missions"
down_revision = "0022_finance_calculation_records"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "work_missions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("success_criteria_json", sa.JSON(), nullable=False),
        sa.Column("policy_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    for column in ("username", "project_id", "status", "created_at"):
        op.create_index(f"ix_work_missions_{column}", "work_missions", [column])
    op.create_table(
        "work_mission_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("mission_id", sa.String(), sa.ForeignKey("work_missions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", sa.String(), sa.ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("trigger_key", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("mission_id", "trigger_key", name="uq_work_mission_trigger"),
        sa.UniqueConstraint("job_id", name="uq_work_mission_job"),
    )
    for column in ("mission_id", "job_id", "username"):
        op.create_index(f"ix_work_mission_runs_{column}", "work_mission_runs", [column])


def downgrade():
    op.drop_table("work_mission_runs")
    op.drop_table("work_missions")
