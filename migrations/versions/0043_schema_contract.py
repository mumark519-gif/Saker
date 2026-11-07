"""Align deployed schema indexes and Chat project references with the ORM."""

import sqlalchemy as sa
from alembic import op

revision = "0043_schema_contract"
down_revision = "0042_work_retry_schedule"
branch_labels = None
depends_on = None

INDEXES = (
    ("mfa_credentials", "id"),
    ("audit_logs", "created_at"),
    ("project_members", "id"),
    ("agent_task_events", "id"),
    ("work_job_events", "id"),
    ("finance_alert_events", "id"),
)


def _index(bind, table, name):
    """Return an existing index definition without assuming a pristine schema.

    Older Falcon deployments sometimes ran ORM schema creation before Alembic.
    PostgreSQL therefore may already contain the indexes this reconciliation
    revision is meant to add. Treat an equivalent index as satisfied while
    still allowing the migration to repair missing or mismatched indexes.
    """
    return next((item for item in sa.inspect(bind).get_indexes(table) if item["name"] == name), None)


def upgrade():
    bind = op.get_bind()
    orphaned = bind.execute(sa.text(
        "SELECT COUNT(*) FROM chats c LEFT JOIN projects p ON c.project_id=p.id "
        "WHERE c.project_id IS NOT NULL AND p.id IS NULL"
    )).scalar()
    if orphaned:
        raise RuntimeError("Chat project references require operator reconciliation before upgrade.")
    chat_project_fk = any(
        key.get("constrained_columns") == ["project_id"]
        and key.get("referred_table") == "projects"
        and key.get("referred_columns") == ["id"]
        for key in sa.inspect(bind).get_foreign_keys("chats")
    )
    if not chat_project_fk:
        with op.batch_alter_table("chats") as batch:
            batch.create_foreign_key("fk_chats_project_id_projects", "projects", ["project_id"], ["id"])
    for table, column in INDEXES:
        name = f"ix_{table}_{column}"
        existing = _index(bind, table, name)
        if existing is None:
            op.create_index(name, table, [column])
        elif existing.get("column_names") != [column] or existing.get("unique"):
            raise RuntimeError(f"Existing index {name} does not match the required schema contract.")
    approval_index = _index(bind, "work_approvals", "ix_work_approvals_scope_hash")
    if approval_index is not None and not approval_index.get("unique"):
        op.drop_index("ix_work_approvals_scope_hash", table_name="work_approvals")
        approval_index = None
    if approval_index is None:
        op.create_index("ix_work_approvals_scope_hash", "work_approvals", ["scope_hash"], unique=True)
    elif approval_index.get("column_names") != ["scope_hash"]:
        raise RuntimeError("Existing approval scope index does not match the required schema contract.")


def downgrade():
    op.drop_index("ix_work_approvals_scope_hash", table_name="work_approvals")
    op.create_index("ix_work_approvals_scope_hash", "work_approvals", ["scope_hash"])
    for table, column in reversed(INDEXES):
        op.drop_index(f"ix_{table}_{column}", table_name=table)
    with op.batch_alter_table("chats") as batch:
        batch.drop_constraint("fk_chats_project_id_projects", type_="foreignkey")
