"""Owner-scoped News follows and durable matching events."""

import sqlalchemy as sa
from alembic import op

revision = "0026_news_alerts"
down_revision = "0025_news_stories"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "news_alerts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("keyword", sa.String(120), nullable=False),
        sa.Column("category", sa.String(80), nullable=True),
        sa.Column("enabled", sa.Integer(), nullable=False),
        sa.Column("last_triggered_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_news_alerts_username", "news_alerts", ["username"])
    op.create_table(
        "news_alert_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("alert_id", sa.String(64), sa.ForeignKey("news_alerts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("story_id", sa.String(64), sa.ForeignKey("news_stories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("alert_id", "story_id", name="uq_news_alert_story"),
    )
    op.create_index("ix_news_alert_events_alert_id", "news_alert_events", ["alert_id"])
    op.create_index("ix_news_alert_events_story_id", "news_alert_events", ["story_id"])
    op.create_index("ix_news_alert_events_username", "news_alert_events", ["username"])


def downgrade():
    op.drop_table("news_alert_events")
    op.drop_table("news_alerts")
