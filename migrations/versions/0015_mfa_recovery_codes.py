"""Single-use MFA account recovery codes."""

import sqlalchemy as sa
from alembic import op

revision = "0015_mfa_recovery_codes"
down_revision = "0014_work_core"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mfa_recovery_codes",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("code_hash", sa.String(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("used_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_mfa_recovery_codes_username",
        "mfa_recovery_codes",
        ["username"],
    )
    op.create_index(
        "ix_mfa_recovery_codes_code_hash",
        "mfa_recovery_codes",
        ["code_hash"],
        unique=True,
    )
    op.create_index(
        "ix_mfa_recovery_codes_used",
        "mfa_recovery_codes",
        ["used"],
    )


def downgrade():
    op.drop_table("mfa_recovery_codes")
