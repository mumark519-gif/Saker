"""Delete old chats and tasks automatically (Settings → Privacy and data → Keep chats and tasks)."""
import sqlalchemy as sa
from alembic import op

revision = "0061_retention_days"
down_revision = "0060_device_kind"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("user_preferences")}
    if "retention_days" not in columns:
        op.add_column("user_preferences", sa.Column("retention_days", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("user_preferences", "retention_days")
