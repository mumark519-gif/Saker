from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import inspect, or_
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    ApiKey,
    AuditLogRecord,
    CodeFile,
    CodeProposal,
    CodeWorkspace,
    DocumentFile,
    Membership,
    Memory,
    MemoryEmbedding,
    Organization,
    Project,
    Subscription,
    User,
)
from app.services.artifact_storage import user_artifact_root
from app.services.document_service import get_storage
from app.services.vector_service import delete_document_index

# Authentication material and encrypted provider credentials are never part of
# a portability export. Provider-side billing identifiers are also excluded.
_EXCLUDED_COLUMNS = {
    "users": {"password"},
    "api_keys": {"key_hash"},
    "verification_tokens": {"token_hash"},
    "mfa_credentials": {"secret_encrypted"},
    "mfa_recovery_codes": {"code_hash"},
    "connector_installations": {"secret_blob"},
    "subscriptions": {"provider_customer_id", "provider_subscription_id"},
}


def _value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _serialize(row: Any) -> dict[str, Any]:
    table = row.__table__.name
    excluded = _EXCLUDED_COLUMNS.get(table, set())
    return {
        column.key: _value(getattr(row, column.key))
        for column in inspect(row).mapper.column_attrs
        if column.key not in excluded
    }


def _model_classes() -> list[type]:
    classes: list[type] = []
    for mapper in Base.registry.mappers:
        model = mapper.class_
        if hasattr(model, "__table__"):
            classes.append(model)
    return sorted(classes, key=lambda model: model.__table__.name)


def build_account_export(db: Session, username: str) -> dict[str, Any]:
    """Build a complete, secret-free export of data attributable to a user."""
    user = db.query(User).filter(User.username == username).one()
    records: dict[str, list[dict[str, Any]]] = {}

    # Most Falcon records are directly tenant-scoped by username.
    for model in _model_classes():
        if model is User or not hasattr(model, "username"):
            continue
        rows = db.query(model).filter(model.username == username).all()
        if rows:
            records[model.__table__.name] = [_serialize(row) for row in rows]

    organizations = db.query(Organization).filter(Organization.owner_username == username).all()
    membership_org_ids = {
        row.organization_id for row in db.query(Membership).filter(Membership.username == username).all()
    }
    organization_ids = membership_org_ids | {row.id for row in organizations}
    if organizations:
        records["organizations"] = [_serialize(row) for row in organizations]
    if organization_ids:
        subscriptions = db.query(Subscription).filter(Subscription.organization_id.in_(organization_ids)).all()
        if subscriptions:
            records["subscriptions"] = [_serialize(row) for row in subscriptions]

    # Code workspace rows are scoped through the user's owned projects.
    project_ids = {row.id for row in db.query(Project).filter(Project.username == username).all()}
    if project_ids:
        for model in (CodeWorkspace, CodeFile, CodeProposal):
            rows = db.query(model).filter(model.project_id.in_(project_ids)).all()
            if rows:
                records[model.__table__.name] = [_serialize(row) for row in rows]

    # Embeddings are tied to owned memories and are portable alongside them.
    memory_ids = {row.id for row in db.query(Memory).filter(Memory.username == username).all()}
    if memory_ids:
        embeddings = db.query(MemoryEmbedding).filter(MemoryEmbedding.memory_id.in_(memory_ids)).all()
        if embeddings:
            records["memory_embeddings"] = [_serialize(row) for row in embeddings]

    # API key metadata is useful to the user, but hashes can never recreate a
    # key and are intentionally suppressed by the serializer.
    keys = db.query(ApiKey).filter(ApiKey.username == username).all()
    if keys:
        records["api_keys"] = [_serialize(row) for row in keys]

    return {
        "format": "falcon-account-export",
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "account": {
            "username": user.username,
            "email": user.email,
            "email_verified": bool(user.email_verified),
            "mfa_enabled": bool(user.mfa_required),
        },
        "records": records,
        "security": {
            "excluded": [
                "password hashes",
                "verification and access tokens",
                "API key hashes",
                "MFA secrets",
                "encrypted connector credentials",
                "provider billing identifiers",
            ]
        },
    }


class AccountDeletionBlocked(ValueError):
    pass


def _remove_artifact_directory(username: str) -> None:
    root = user_artifact_root(username)
    if not root.exists():
        return
    for path in sorted(root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        if path.is_file() or path.is_symlink():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            path.rmdir()
    root.rmdir()


def delete_account_data(db: Session, username: str) -> str:
    """Permanently erase one account after lifecycle blockers are cleared."""
    user = db.query(User).filter(User.username == username).one()
    del user  # Existence is established; the row is removed through Core below.
    owned_organizations = db.query(Organization).filter(Organization.owner_username == username).all()
    owned_org_ids = {organization.id for organization in owned_organizations}

    for organization in owned_organizations:
        member_count = db.query(Membership).filter(Membership.organization_id == organization.id).count()
        if member_count > 1:
            raise AccountDeletionBlocked("Transfer ownership or remove other members before deleting this account.")
        subscriptions = db.query(Subscription).filter(Subscription.organization_id == organization.id).populate_existing().all()
        # Retained customer/subscription references are billing history, not a
        # live obligation after verified cancellation. Unknown and unsettled
        # states remain blockers; never treat a pending cancellation as final.
        if any(
            (subscription.plan != "free" or subscription.provider_subscription_id)
            and subscription.status not in {"canceled", "cancelled"}
            for subscription in subscriptions
        ):
            raise AccountDeletionBlocked(
                "Cancel the paid subscription in Plans & billing before deleting this account."
            )

    project_ids = {project.id for project in db.query(Project).filter(Project.username == username).all()}
    memory_ids = {memory.id for memory in db.query(Memory).filter(Memory.username == username).all()}
    documents = db.query(DocumentFile).filter_by(username=username).all()

    # Remove non-database copies before making the account unreachable.
    storage = get_storage()
    cleanup_errors: list[str] = []
    for document in documents:
        try:
            delete_document_index(username, document.id, session=db)
            storage.delete(document.storage_key)
        except Exception:
            cleanup_errors.append(document.id)
    try:
        _remove_artifact_directory(username)
    except Exception:
        cleanup_errors.append("generated_artifacts")
    if cleanup_errors:
        raise AccountDeletionBlocked("Falcon could not securely erase all stored files. Account deletion was stopped.")

    deletion_id = uuid4().hex
    for table in reversed(Base.metadata.sorted_tables):
        clauses = []
        if "username" in table.c:
            clauses.append(table.c.username == username)
        if "owner_username" in table.c:
            clauses.append(table.c.owner_username == username)
        if project_ids and "project_id" in table.c:
            clauses.append(table.c.project_id.in_(project_ids))
        if owned_org_ids and "organization_id" in table.c:
            clauses.append(table.c.organization_id.in_(owned_org_ids))
        if memory_ids and "memory_id" in table.c:
            clauses.append(table.c.memory_id.in_(memory_ids))
        if not clauses:
            continue
        predicate = or_(*clauses)
        if table.name == AuditLogRecord.__tablename__:
            db.execute(
                table.update()
                .where(predicate)
                .values(
                    username=None,
                    organization_id=None,
                    details={"account_deleted": True},
                )
            )
        else:
            db.execute(table.delete().where(predicate))

    db.add(
        AuditLogRecord(
            username=None,
            organization_id=None,
            event="account.deleted",
            details={"deletion_id": deletion_id},
        )
    )
    db.commit()
    return deletion_id
