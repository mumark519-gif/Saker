"""Encrypt previously prepared Work form fields without changing the API contract."""

import json

import sqlalchemy as sa
from alembic import op

from app.services.security_service import decrypt_secret, encrypt_secret

revision = "0035_encrypt_work_form_fields"
down_revision = "0034_work_action_start"
branch_labels = None
depends_on = None


def _actions():
    return sa.table(
        "work_actions",
        sa.column("id", sa.String()),
        sa.column("action_type", sa.String()),
        sa.column("payload_json", sa.JSON()),
    )


def upgrade():
    actions = _actions()
    connection = op.get_bind()
    rows = connection.execute(sa.select(actions.c.id, actions.c.payload_json).where(
        actions.c.action_type == "submit_form"
    )).mappings()
    for row in rows:
        payload = row["payload_json"] or {}
        if not isinstance(payload, dict) or "fields" not in payload or "fields_encrypted" in payload:
            continue
        updated = {key: value for key, value in payload.items() if key != "fields"}
        updated["fields_encrypted"] = encrypt_secret(json.dumps(payload["fields"], separators=(",", ":")))
        connection.execute(sa.update(actions).where(actions.c.id == row["id"]).values(payload_json=updated))


def downgrade():
    actions = _actions()
    connection = op.get_bind()
    rows = connection.execute(sa.select(actions.c.id, actions.c.payload_json).where(
        actions.c.action_type == "submit_form"
    )).mappings()
    for row in rows:
        payload = row["payload_json"] or {}
        if not isinstance(payload, dict) or "fields_encrypted" not in payload:
            continue
        fields = json.loads(decrypt_secret(payload["fields_encrypted"]))
        updated = {key: value for key, value in payload.items() if key != "fields_encrypted"}
        updated["fields"] = fields
        connection.execute(sa.update(actions).where(actions.c.id == row["id"]).values(payload_json=updated))
