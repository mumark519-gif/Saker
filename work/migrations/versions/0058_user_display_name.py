"""The name Saker greets people by, from Google or GitHub sign-in."""
import sqlalchemy as sa
from alembic import op

revision = "0058_user_display_name"
down_revision = "0057_phone_contacts"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    if "display_name" not in columns:
        op.add_column("users", sa.Column("display_name", sa.String(80), nullable=True))


def downgrade():
    op.drop_column("users", "display_name")
