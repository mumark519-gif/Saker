"""Persist owner-scoped user-entered Trips without temporary provider geocoding data."""

import sqlalchemy as sa
from alembic import op

revision = "0028_map_trips"
down_revision = "0027_news_story_revisions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "map_trips",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("mode", sa.String(24), nullable=False),
        sa.Column("stops_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_map_trips_username", "map_trips", ["username"])
    op.create_index("ix_map_trips_project_id", "map_trips", ["project_id"])


def downgrade():
    op.drop_table("map_trips")
