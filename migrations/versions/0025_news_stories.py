"""Persist source-attributed News stories, saved items, and feed health."""

import sqlalchemy as sa
from alembic import op

revision = "0025_news_stories"
down_revision = "0024_work_mission_schedule"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "news_stories",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("canonical_url", sa.String(2048), nullable=False, unique=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("source_name", sa.String(160), nullable=False),
        sa.Column("feed_url", sa.String(2048), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("cluster_key", sa.String(64), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
    )
    for field in ("source_name", "category", "cluster_key", "published_at", "last_seen_at"):
        op.create_index(f"ix_news_stories_{field}", "news_stories", [field])
    op.create_table(
        "news_saved_stories",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("story_id", sa.String(64), sa.ForeignKey("news_stories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("username", "story_id", name="uq_news_saved_owner_story"),
    )
    op.create_index("ix_news_saved_stories_username", "news_saved_stories", ["username"])
    op.create_index("ix_news_saved_stories_story_id", "news_saved_stories", ["story_id"])
    op.create_table(
        "news_feed_states",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("source_name", sa.String(160), nullable=False),
        sa.Column("feed_url", sa.String(2048), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(), nullable=True),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("last_error_type", sa.String(120), nullable=True),
        sa.Column("story_count", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("news_feed_states")
    op.drop_table("news_saved_stories")
    op.drop_table("news_stories")
