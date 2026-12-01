"""Persist publisher-observed News story revisions for actual update timelines."""

import sqlalchemy as sa
from alembic import op

revision = "0027_news_story_revisions"
down_revision = "0026_news_alerts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "news_story_revisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("story_id", sa.String(64), sa.ForeignKey("news_stories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("source_name", sa.String(160), nullable=False),
        sa.Column("feed_url", sa.String(2048), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_news_story_revisions_story_id", "news_story_revisions", ["story_id"])
    op.create_index("ix_news_story_revisions_observed_at", "news_story_revisions", ["observed_at"])


def downgrade():
    op.drop_table("news_story_revisions")
