"""Persist bounded owner-scoped user GeoJSON layers."""

import sqlalchemy as sa
from alembic import op

revision = "0029_map_layers"
down_revision = "0028_map_trips"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "map_layers",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("geojson_json", sa.JSON(), nullable=False),
        sa.Column("feature_count", sa.Integer(), nullable=False),
        sa.Column("bbox_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_map_layers_username", "map_layers", ["username"])
    op.create_index("ix_map_layers_project_id", "map_layers", ["project_id"])


def downgrade():
    op.drop_table("map_layers")
