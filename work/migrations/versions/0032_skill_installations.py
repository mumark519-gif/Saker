"""Persist account-scoped built-in skill enablement."""
import sqlalchemy as sa
from alembic import op

revision = "0032_skill_installations"
down_revision = "0031_work_mission_webhook"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "skill_installations",
        sa.Column("username", sa.String(), sa.ForeignKey("users.username"), primary_key=True),
        sa.Column("skill_id", sa.String(120), primary_key=True),
        sa.Column("enabled", sa.Integer(), nullable=False),
        sa.Column("installed_version", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("skill_installations")
