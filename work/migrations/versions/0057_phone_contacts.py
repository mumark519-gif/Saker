"""Texts and WhatsApp messages: the person's confirmed number."""
import sqlalchemy as sa
from alembic import op

revision = "0057_phone_contacts"
down_revision = "0056_page_data"
branch_labels = None
depends_on = None


def upgrade():
    if "phone_contacts" in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.create_table(
        "phone_contacts",
        sa.Column("username", sa.String(), sa.ForeignKey("users.username", ondelete="CASCADE"), primary_key=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False, server_default="whatsapp"),
        sa.Column("level", sa.String(12), nullable=False, server_default="important"),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("code_hash", sa.String(64), nullable=True),
        sa.Column("code_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sent_today", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sent_day", sa.String(10), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("phone_contacts")
