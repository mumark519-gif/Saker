"""Provider-verified company identities and publisher-text mentions."""
import sqlalchemy as sa
from alembic import op

revision = "0038_company_news_entities"
down_revision = "0037_plugin_installations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "finance_company_entities",
        sa.Column("symbol", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("provider", sa.String(120), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "news_story_company_mentions",
        sa.Column("story_id", sa.String(64), sa.ForeignKey("news_stories.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("symbol", sa.String(32), sa.ForeignKey("finance_company_entities.symbol", ondelete="CASCADE"), primary_key=True),
        sa.Column("match_reason", sa.String(20), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_news_story_company_mentions_symbol", "news_story_company_mentions", ["symbol"])


def downgrade():
    op.drop_index("ix_news_story_company_mentions_symbol", table_name="news_story_company_mentions")
    op.drop_table("news_story_company_mentions")
    op.drop_table("finance_company_entities")
