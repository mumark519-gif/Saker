"""Linked devices can be a Chrome browser or a computer running Saker for desktop (computer use)."""
import sqlalchemy as sa
from alembic import op

revision = "0060_device_kind"
down_revision = "0059_reply_language"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("chrome_devices")}
    if "kind" not in columns:
        op.add_column("chrome_devices", sa.Column("kind", sa.String(16), nullable=False, server_default="chrome"))


def downgrade():
    op.drop_column("chrome_devices", "kind")
