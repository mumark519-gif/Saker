"""Saker for Chrome: linked browsers and the steps waiting for them."""
import sqlalchemy as sa
from alembic import op

revision = "0053_chrome_extension"
down_revision = "0052_artifact_pages"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "chrome_devices" not in tables:
        op.create_table(
            "chrome_devices",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("username", sa.String(), sa.ForeignKey("users.username"), nullable=False, index=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("code_hash", sa.String(64), nullable=True, index=True),
            sa.Column("code_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("token_hash", sa.String(64), nullable=True, unique=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "chrome_commands" not in tables:
        op.create_table(
            "chrome_commands",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("device_id", sa.String(32), sa.ForeignKey("chrome_devices.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("username", sa.String(), sa.ForeignKey("users.username"), nullable=False),
            sa.Column("action", sa.String(24), nullable=False),
            sa.Column("args_json", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False, index=True),
            sa.Column("result_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade():
    op.drop_table("chrome_commands")
    op.drop_table("chrome_devices")
