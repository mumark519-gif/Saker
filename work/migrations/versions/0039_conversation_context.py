"""Durable, server-validated conversation context references."""
import sqlalchemy as sa
from alembic import op

revision = "0039_conversation_context"
down_revision = "0038_company_news_entities"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chats", sa.Column("context_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))


def downgrade():
    with op.batch_alter_table("chats") as batch:
        batch.drop_column("context_json")
