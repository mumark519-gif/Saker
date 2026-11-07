"""Track worker and scheduler process health."""

import sqlalchemy as sa
from alembic import op

revision = "0030_runtime_heartbeats"
down_revision = "0029_map_layers"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "runtime_heartbeats",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("cycles", sa.Integer(), nullable=False),
        sa.Column("last_error_type", sa.String(120), nullable=True),
    )
    op.create_index("ix_runtime_heartbeats_role", "runtime_heartbeats", ["role"])
    op.create_index("ix_runtime_heartbeats_observed_at", "runtime_heartbeats", ["observed_at"])


def downgrade():
    op.drop_table("runtime_heartbeats")
