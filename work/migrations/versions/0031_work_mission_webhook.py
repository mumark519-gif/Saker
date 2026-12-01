"""Add revocable bearer-secret trigger to canonical Work Missions."""

import sqlalchemy as sa
from alembic import op

revision = "0031_work_mission_webhook"
down_revision = "0030_runtime_heartbeats"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("work_missions", sa.Column("webhook_secret_hash", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("work_missions", "webhook_secret_hash")
