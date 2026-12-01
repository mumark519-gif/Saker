"""Persist user automations."""
import sqlalchemy as sa
from alembic import op

revision = "0005_automations"
down_revision = "0004_integrations_and_skills"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "automations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("schedule", sa.String(), nullable=True),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("approval_required", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_automations_username", "automations", ["username"])
    op.create_index("ix_automations_project_id", "automations", ["project_id"])
    op.create_index("ix_automations_next_run_at", "automations", ["next_run_at"])


def downgrade():
    op.drop_index("ix_automations_next_run_at", table_name="automations")
    op.drop_index("ix_automations_project_id", table_name="automations")
    op.drop_index("ix_automations_username", table_name="automations")
    op.drop_table("automations")
