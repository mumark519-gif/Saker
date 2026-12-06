"""Saker Care: plans per project, and the ideas Saker brings."""
import sqlalchemy as sa
from alembic import op

revision = "0049_saker_care"
down_revision = "0048_work_job_starred"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("care_plans"):
        op.create_table(
            "care_plans",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("username", sa.String(), sa.ForeignKey("users.username"), nullable=False, index=True),
            sa.Column("project_id", sa.String(64), nullable=False, unique=True, index=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("about", sa.Text(), nullable=False, server_default=""),
            sa.Column("goals", sa.Text(), nullable=False, server_default=""),
            sa.Column("cadence", sa.String(16), nullable=False, server_default="weekly"),
            sa.Column("auto_apply", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True, index=True),
            sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_job_id", sa.String(64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    if not inspector.has_table("care_ideas"):
        op.create_table(
            "care_ideas",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("plan_id", sa.String(32), sa.ForeignKey("care_plans.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("username", sa.String(), sa.ForeignKey("users.username"), nullable=False, index=True),
            sa.Column("project_id", sa.String(64), nullable=False, index=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("why", sa.Text(), nullable=False, server_default=""),
            sa.Column("example", sa.Text(), nullable=False, server_default=""),
            sa.Column("evidence_json", sa.JSON(), nullable=False),
            sa.Column("action", sa.Text(), nullable=False, server_default=""),
            sa.Column("impact", sa.String(16), nullable=False, server_default="medium"),
            sa.Column("effort", sa.String(16), nullable=False, server_default="medium"),
            sa.Column("safe", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("status", sa.String(16), nullable=False, server_default="new", index=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("job_id", sa.String(64), nullable=True),
            sa.Column("source_job_id", sa.String(64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade():
    op.drop_table("care_ideas")
    op.drop_table("care_plans")
