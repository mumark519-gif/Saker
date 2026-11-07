"""Persist server-captured Chat source provenance without inventing legacy receipts."""
import sqlalchemy as sa
from alembic import op

revision = "0045_chat_sources"
down_revision = "0044_connector_binding"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversations", sa.Column("sources_json", sa.JSON(), nullable=True))


def downgrade():
    # Refuse silent loss of the evidence attached to existing answers.
    rows = op.get_bind().execute(sa.text(
        "SELECT sources_json FROM conversations WHERE sources_json IS NOT NULL"
    ))
    if any(row[0] not in (None, "null", "[]", []) for row in rows):
        raise RuntimeError("Export or remove Chat source receipts before downgrading.")
    op.drop_column("conversations", "sources_json")
