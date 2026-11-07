"""Add durable approval state to automations."""
import sqlalchemy as sa
from alembic import op

revision = "0006_automation_approvals"
down_revision = "0005_automations"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("automations", sa.Column("approved", sa.Integer(), nullable=False, server_default="0"))

def downgrade():
    op.drop_column("automations", "approved")
