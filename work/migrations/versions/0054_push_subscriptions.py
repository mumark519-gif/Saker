"""Push notifications to phones and computers."""
import sqlalchemy as sa
from alembic import op

revision = "0054_push_subscriptions"
down_revision = "0053_chrome_extension"
branch_labels = None
depends_on = None


def upgrade():
    if "push_subscriptions" in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("username", sa.String(), sa.ForeignKey("users.username", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("endpoint_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("p256dh", sa.String(200), nullable=False),
        sa.Column("auth", sa.String(100), nullable=False),
        sa.Column("device", sa.String(120), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_table("push_subscriptions")
