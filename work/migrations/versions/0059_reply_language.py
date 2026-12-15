"""The language Saker replies in (Settings > Personalization); 'auto' follows the message."""
import sqlalchemy as sa
from alembic import op

revision = "0059_reply_language"
down_revision = "0058_user_display_name"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("user_preferences")}
    if "reply_language" not in columns:
        op.add_column("user_preferences", sa.Column("reply_language", sa.String(40), nullable=False, server_default="auto"))


def downgrade():
    op.drop_column("user_preferences", "reply_language")
