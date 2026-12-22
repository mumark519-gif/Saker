from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import (
    false as sa_false,
)
from sqlalchemy import (
    true as sa_true,
)

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    username = Column(
        String,
        unique=True,
        index=True,
        nullable=False,
    )

    email = Column(
        String,
        unique=True,
        index=True,
        nullable=True,
    )

    password = Column(String, nullable=False)
    email_verified = Column(Integer, nullable=False, default=0)
    mfa_required = Column(Integer, nullable=False, default=0)
    # What Saker calls the person (the greeting): their first name from Google or GitHub sign-in.
    display_name = Column(String(80), nullable=True)


class SkillInstallation(Base):
    __tablename__ = "skill_installations"
    username = Column(String, ForeignKey("users.username"), primary_key=True)
    skill_id = Column(String(120), primary_key=True)
    enabled = Column(Integer, nullable=False, default=0)
    installed_version = Column(String(40), nullable=False, default="1.0.0")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    username = Column(String, ForeignKey("users.username"), primary_key=True)
    work_enabled = Column(Integer, nullable=False, default=1)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class UserPreference(Base):
    __tablename__ = "user_preferences"
    username = Column(String, ForeignKey("users.username"), primary_key=True)
    custom_instructions = Column(Text, nullable=False, default="")
    reply_language = Column(String(40), nullable=False, default="auto", server_default="auto")
    # Delete chats and tasks not used for this many days (None: keep them until the person deletes them).
    retention_days = Column(Integer, nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(String(64), primary_key=True)
    username = Column(String, ForeignKey("users.username"), nullable=False, index=True)
    event_key = Column(String(256), nullable=False)
    kind = Column(String(40), nullable=False)
    mission_id = Column(String(32), nullable=True)
    work_job_id = Column(String(64), nullable=True)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint("username", "event_key", name="uq_notification_owner_event"),)


class PushSubscription(Base):
    """A phone or computer that gets Saker's notifications as system notifications (Web Push)."""
    __tablename__ = "push_subscriptions"
    id = Column(String(32), primary_key=True)
    username = Column(String, ForeignKey("users.username", ondelete="CASCADE"), nullable=False, index=True)
    endpoint = Column(Text, nullable=False)
    endpoint_hash = Column(String(64), nullable=False, unique=True)
    p256dh = Column(String(200), nullable=False)
    auth = Column(String(100), nullable=False)
    device = Column(String(120), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    last_sent_at = Column(DateTime(timezone=True), nullable=True)


class PhoneContact(Base):
    """Where Saker texts or WhatsApps the person, once they've confirmed the number with a code."""
    __tablename__ = "phone_contacts"
    username = Column(String, ForeignKey("users.username", ondelete="CASCADE"), primary_key=True)
    phone = Column(String(20), nullable=False)
    channel = Column(String(10), nullable=False, default="whatsapp")  # whatsapp | sms
    level = Column(String(12), nullable=False, default="important")  # important | everything
    verified = Column(Boolean, nullable=False, default=False)
    code_hash = Column(String(64), nullable=True)
    code_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    sent_today = Column(Integer, nullable=False, default=0)
    sent_day = Column(String(10), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class PluginInstallation(Base):
    __tablename__ = "plugin_installations"
    username = Column(String, ForeignKey("users.username"), primary_key=True)
    plugin_id = Column(String(120), primary_key=True)
    enabled = Column(Integer, nullable=False, default=0)
    installed_version = Column(String(40), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Chat(Base):
    __tablename__ = "chats"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    username = Column(
        String,
        index=True,
    )

    title = Column(
        String,
        default="New Chat",
    )
    context_json = Column(JSON, nullable=False, default=dict)

    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    username = Column(
        String,
        index=True,
    )

    chat_id = Column(
        Integer,
        ForeignKey("chats.id"),
    )

    role = Column(String)

    message = Column(String)

    # Server-captured source provenance; legacy messages have no such receipt.
    sources = Column("sources_json", JSON, nullable=True)

    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
    )


class DocumentFile(Base):
    __tablename__ = "document_files"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    folder = Column(String, nullable=False, default="", index=True)
    original_filename = Column(String, nullable=False)
    stored_filename = Column(String, nullable=False)
    storage_key = Column(String, nullable=False, unique=True, index=True)
    content_type = Column(String, nullable=True)
    extension = Column(String, nullable=False, index=True)
    size_bytes = Column(BigInteger, nullable=False, default=0)
    status = Column(String, nullable=False, default="processing", index=True)
    error = Column(Text, nullable=True)
    text_content = Column(Text, nullable=True)
    extracted_characters = Column(Integer, nullable=False, default=0)
    page_count = Column(Integer, nullable=True)
    metadata_json = Column(JSON, nullable=False, default=dict)
    index_revision = Column(Integer, nullable=False, default=1)
    indexed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class ChatDocumentAttachment(Base):
    __tablename__ = "chat_document_attachments"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, nullable=False, index=True)
    chat_id = Column(Integer, ForeignKey("chats.id"), nullable=False, index=True)
    document_id = Column(String, ForeignKey("document_files.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class DocumentEmbedding(Base):
    __tablename__ = "document_embeddings"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    document_id = Column(String, nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    text_content = Column(Text, nullable=False)
    metadata_json = Column(JSON, nullable=False, default=dict)
    embedding = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class Memory(Base):
    __tablename__ = "memories"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    username = Column(
        String,
        index=True,
    )

    key = Column(
        String,
        index=True,
    )

    value = Column(String)

    category = Column(
        String,
        default="general",
    )

    importance = Column(
        Integer,
        default=5,
    )

    confidence = Column(
        Integer,
        default=100,
    )

    access_count = Column(
        Integer,
        default=0,
    )

    created_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
    )

    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class MemoryEmbedding(Base):
    __tablename__ = "memory_embeddings"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
    )

    memory_id = Column(
        Integer,
        ForeignKey("memories.id"),
        nullable=False,
    )

    model = Column(
        String,
        nullable=False,
    )

    embedding = Column(
        JSON,
        nullable=False,
    )


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    owner_username = Column(String, nullable=False, index=True)
    plan = Column(String, nullable=False, default="free")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Membership(Base):
    __tablename__ = "memberships"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False, default="user")


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    plan = Column(String, nullable=False, default="free")
    status = Column(String, nullable=False, default="active")
    provider_customer_id = Column(String, nullable=True)
    provider_subscription_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class UsageRecord(Base):
    __tablename__ = "usage_records"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=True, index=True)
    username = Column(String, nullable=False, index=True)
    provider = Column(String, nullable=True)
    model = Column(String, nullable=True)
    kind = Column(String, nullable=False, default="chat")
    tokens_in = Column(Integer, nullable=True)
    tokens_out = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(String, primary_key=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    name = Column(String, nullable=False)
    key_prefix = Column(String, nullable=False, index=True)
    key_hash = Column(String, nullable=False, unique=True, index=True)
    revoked = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_used_at = Column(DateTime, nullable=True)


class AuditLogRecord(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=True, index=True)
    username = Column(String, nullable=True, index=True)
    event = Column(String, nullable=False, index=True)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class Project(Base):
    __tablename__ = "projects"
    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=False, default="")
    instructions = Column(Text, nullable=False, default="")
    context_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class ProjectMember(Base):
    __tablename__ = "project_members"
    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False, default="editor")


class CodeWorkspace(Base):
    """Source workspace, scoped to an owned Project; never a host filesystem root."""

    __tablename__ = "code_workspaces"
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    revision = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class CodeFile(Base):
    __tablename__ = "code_files"
    __table_args__ = (UniqueConstraint("project_id", "path_key", name="uq_code_file_path"),)
    id = Column(String, primary_key=True)
    project_id = Column(
        String, ForeignKey("code_workspaces.project_id", ondelete="CASCADE"), nullable=False, index=True
    )
    path = Column(String(500), nullable=False)
    path_key = Column(String(500), nullable=False)
    content = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)
    size_bytes = Column(Integer, nullable=False)


class CodeProposal(Base):
    __tablename__ = "code_proposals"
    id = Column(String, primary_key=True)
    project_id = Column(
        String, ForeignKey("code_workspaces.project_id", ondelete="CASCADE"), nullable=False, index=True
    )
    username = Column(String, nullable=False, index=True)
    title = Column(String(200), nullable=False)
    base_revision = Column(Integer, nullable=False)
    applied_revision = Column(Integer, nullable=True)
    status = Column(String(20), nullable=False, default="pending", index=True)
    changes_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    decided_at = Column(DateTime, nullable=True)


class AgentTask(Base):
    __tablename__ = "agent_tasks"
    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    goal = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="queued", index=True)
    priority = Column(Integer, nullable=False, default=50)
    input_json = Column(JSON, nullable=False, default=dict)
    output_json = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    approval_required = Column(Integer, nullable=False, default=0)
    approved = Column(Integer, nullable=False, default=0)
    started_at = Column(DateTime, nullable=True)
    retry_after = Column(DateTime(timezone=True), nullable=True, index=True)
    retry_count = Column(Integer, nullable=False, default=0)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class AgentTaskEvent(Base):
    __tablename__ = "agent_task_events"
    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(String, ForeignKey("agent_tasks.id"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    event_type = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class FinanceWatchlist(Base):
    __tablename__ = "finance_watchlists"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class FinanceWatchlistItem(Base):
    __tablename__ = "finance_watchlist_items"
    __table_args__ = (
        UniqueConstraint(
            "watchlist_id",
            "symbol",
            "asset_type",
            name="uq_finance_watchlist_item_symbol",
        ),
    )

    id = Column(String, primary_key=True)
    watchlist_id = Column(
        String,
        ForeignKey("finance_watchlists.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    username = Column(String, nullable=False, index=True)
    symbol = Column(String, nullable=False, index=True)
    asset_type = Column(String, nullable=False, default="stock", index=True)
    notes = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class FinanceAlert(Base):
    __tablename__ = "finance_alerts"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    watchlist_id = Column(
        String,
        ForeignKey("finance_watchlists.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    symbol = Column(String, nullable=False, index=True)
    asset_type = Column(String, nullable=False, default="stock", index=True)
    condition = Column(String, nullable=False)
    threshold = Column(Float, nullable=False)
    quote_currency = Column(String, nullable=True)
    label = Column(String, nullable=False, default="")
    enabled = Column(Integer, nullable=False, default=1, index=True)
    status = Column(String, nullable=False, default="active", index=True)
    check_interval_minutes = Column(Integer, nullable=False, default=15)
    last_value = Column(Float, nullable=True)
    last_checked_at = Column(DateTime, nullable=True)
    next_check_at = Column(DateTime, nullable=True, index=True)
    triggered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class FinanceAlertEvent(Base):
    __tablename__ = "finance_alert_events"

    id = Column(Integer, primary_key=True, index=True)
    alert_id = Column(
        String,
        ForeignKey("finance_alerts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    username = Column(String, nullable=False, index=True)
    event_type = Column(String, nullable=False, index=True)
    observed_value = Column(Float, nullable=True)
    threshold = Column(Float, nullable=False)
    message = Column(Text, nullable=False)
    source_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class Automation(Base):
    __tablename__ = "automations"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    name = Column(String, nullable=False)
    instruction = Column(Text, nullable=False)
    schedule = Column(String, nullable=True)
    enabled = Column(Integer, nullable=False, default=1)
    approval_required = Column(Integer, nullable=False, default=1)
    approved = Column(Integer, nullable=False, default=0)
    last_run_at = Column(DateTime, nullable=True)
    next_run_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class ScheduledTask(Base):
    __tablename__ = "scheduled_tasks"
    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    goal = Column(Text, nullable=False)
    cron = Column(String, nullable=False)
    enabled = Column(Integer, nullable=False, default=1)
    next_run_at = Column(DateTime, nullable=True, index=True)
    last_run_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    user_agent = Column(Text, nullable=True)
    ip_address = Column(String, nullable=True)
    revoked = Column(Integer, nullable=False, default=0, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at = Column(DateTime, nullable=False, index=True)
    last_seen_at = Column(DateTime, nullable=True)


class SocialIdentity(Base):
    __tablename__ = "social_identities"
    __table_args__ = (UniqueConstraint("provider", "subject", name="uq_social_provider_subject"),)
    id = Column(String, primary_key=True)
    username = Column(String, ForeignKey("users.username", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String, nullable=False, index=True)
    subject = Column(String, nullable=False)
    email = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_login_at = Column(DateTime, nullable=True)


class OAuthLoginState(Base):
    __tablename__ = "oauth_login_states"
    id = Column(String, primary_key=True)
    state_hash = Column(String, nullable=False, unique=True, index=True)
    provider = Column(String, nullable=False, index=True)
    link_username = Column(String, ForeignKey("users.username", ondelete="CASCADE"), nullable=True, index=True)
    verifier_encrypted = Column(Text, nullable=False)
    return_to = Column(String, nullable=False, default="/")
    expires_at = Column(DateTime, nullable=False, index=True)
    used = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class VerificationToken(Base):
    __tablename__ = "verification_tokens"
    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    token_hash = Column(String, nullable=False, unique=True, index=True)
    purpose = Column(String, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    used = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class MFACredential(Base):
    __tablename__ = "mfa_credentials"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, nullable=False, unique=True, index=True)
    secret_encrypted = Column(Text, nullable=False)
    enabled = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class MFARecoveryCode(Base):
    __tablename__ = "mfa_recovery_codes"
    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    code_hash = Column(String, nullable=False, unique=True, index=True)
    used = Column(Integer, nullable=False, default=0, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    used_at = Column(DateTime, nullable=True)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    id = Column(String, primary_key=True)
    provider = Column(String, nullable=False, index=True)
    event_id = Column(String, nullable=False, unique=True, index=True)
    payload = Column(JSON, nullable=False, default=dict)
    processed = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ConnectorInstallation(Base):
    __tablename__ = "connector_installations"
    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    connector_id = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="pending")
    secret_blob = Column(Text, nullable=True)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class ConnectorAction(Base):
    """A durable connector operation with an exact approval boundary."""

    __tablename__ = "connector_actions"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    connector_id = Column(String, nullable=False, index=True)
    operation = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="pending_approval", index=True)
    parameters_json = Column(JSON, nullable=False, default=dict)
    connection_binding = Column(String(64), nullable=True)
    result_json = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    completed_at = Column(DateTime, nullable=True)


class WorkSession(Base):
    """A user-owned Work browser session with encrypted runtime state."""

    __tablename__ = "work_sessions"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    current_url = Column(Text, nullable=False)
    title = Column(String, nullable=False, default="")
    text_excerpt = Column(Text, nullable=False, default="")
    runtime_mode = Column(String, nullable=False, default="public_http", index=True)
    browser_state_encrypted = Column(Text, nullable=True)
    page_json = Column(JSON, nullable=True)
    screenshot_path = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class WorkAction(Base):
    """Durable, reviewable action record for a Work session."""

    __tablename__ = "work_actions"

    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("work_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    action_type = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="completed", index=True)
    target_url = Column(Text, nullable=False)
    payload_json = Column(JSON, nullable=False, default=dict)
    result_json = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    started_at = Column(DateTime, nullable=True, index=True)
    completed_at = Column(DateTime, nullable=True)


class WorkMission(Base):
    """Durable objective whose executions are canonical Work jobs."""

    __tablename__ = "work_missions"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    objective = Column(Text, nullable=False)
    success_criteria_json = Column(JSON, nullable=False, default=list)
    policy_json = Column(JSON, nullable=False, default=dict)
    webhook_secret_hash = Column(String(64), nullable=True)
    schedule_cron = Column(String(120), nullable=True)
    next_run_at = Column(DateTime, nullable=True, index=True)
    last_run_at = Column(DateTime, nullable=True)
    status = Column(String, nullable=False, default="active", index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class WorkMissionRun(Base):
    """Idempotent manual Mission trigger bound to one existing Work job."""

    __tablename__ = "work_mission_runs"
    __table_args__ = (
        UniqueConstraint("mission_id", "trigger_key", name="uq_work_mission_trigger"),
        UniqueConstraint("job_id", name="uq_work_mission_job"),
    )

    id = Column(String, primary_key=True)
    mission_id = Column(String, ForeignKey("work_missions.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id = Column(String, ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    trigger_key = Column(String(128), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class WorkJob(Base):
    """Persistent unit of Saker Work, always owned by a Project."""

    __tablename__ = "work_jobs"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    goal = Column(Text, nullable=False)
    title = Column(String(200), nullable=False, default="")
    starred = Column(Boolean, nullable=False, default=False, server_default=sa_false())
    kind = Column(String, nullable=False, default="general", index=True)
    status = Column(String, nullable=False, default="pending", index=True)
    plan_json = Column(JSON, nullable=False, default=dict)
    permissions_json = Column(JSON, nullable=False, default=dict)
    budget_json = Column(JSON, nullable=False, default=dict)
    consumed_json = Column(JSON, nullable=False, default=dict)
    criterion_json = Column(JSON, nullable=True)
    repair_cycles = Column(Integer, nullable=False, default=0)
    proof_json = Column(JSON, nullable=True)
    current_step_id = Column(String, nullable=True, index=True)
    tools_used_json = Column(JSON, nullable=False, default=list)
    artifacts_json = Column(JSON, nullable=False, default=list)
    result_json = Column(JSON, nullable=True)
    verification_json = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    cancel_requested = Column(Integer, nullable=False, default=0)
    runner_token = Column(String(64), nullable=True)
    pause_requested = Column(Integer, nullable=False, default=0)
    runner_generation = Column(Integer, nullable=False, default=0)
    runner_lease_expires_at = Column(DateTime, nullable=True)
    retry_after = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)


class WorkStep(Base):
    """One durable job step with explicit attempted and verified states."""

    __tablename__ = "work_steps"
    __table_args__ = (UniqueConstraint("job_id", "position", name="uq_work_step_position"),)

    id = Column(String, primary_key=True)
    job_id = Column(String, ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    position = Column(Integer, nullable=False)
    title = Column(Text, nullable=False)
    kind = Column(String, nullable=False, default="reasoning")
    capability = Column(String, nullable=True, index=True)
    risk_level = Column(Integer, nullable=False, default=0)
    approval_required = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default="pending", index=True)
    depends_on_json = Column(JSON, nullable=False, default=list)
    success_criteria_json = Column(JSON, nullable=False, default=list)
    input_json = Column(JSON, nullable=False, default=dict)
    result_json = Column(JSON, nullable=True)
    verification_json = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)


class WorkObservation(Base):
    __tablename__ = "work_observations"

    id = Column(String, primary_key=True)
    job_id = Column(String, ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    step_id = Column(String, ForeignKey("work_steps.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    kind = Column(String, nullable=False, index=True)
    summary = Column(Text, nullable=False)
    evidence_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class WorkApproval(Base):
    __tablename__ = "work_approvals"

    id = Column(String, primary_key=True)
    job_id = Column(String, ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    step_id = Column(String, ForeignKey("work_steps.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    scope_hash = Column(String(64), nullable=False, unique=True, index=True)
    risk_level = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="pending", index=True)
    requested_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    decided_at = Column(DateTime, nullable=True)
    decided_by = Column(String, nullable=True)


class WorkCheckpoint(Base):
    __tablename__ = "work_checkpoints"
    __table_args__ = (UniqueConstraint("job_id", "sequence", name="uq_work_checkpoint_sequence"),)

    id = Column(String, primary_key=True)
    job_id = Column(String, ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    state_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class WorkJobEvent(Base):
    __tablename__ = "work_job_events"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String, ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    event_type = Column(String, nullable=False, index=True)
    message = Column(Text, nullable=False)
    payload_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class WorkExecutionAction(Base):
    """Idempotent, durable coding action owned by a Work job."""

    __tablename__ = "work_execution_actions"
    __table_args__ = (UniqueConstraint("job_id", "idempotency_key", name="uq_work_execution_action_key"),)

    id = Column(String, primary_key=True)
    job_id = Column(String, ForeignKey("work_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    action_type = Column(String, nullable=False, index=True)
    idempotency_key = Column(String(128), nullable=False)
    status = Column(String, nullable=False, default="planned", index=True)
    input_json = Column(JSON, nullable=False, default=dict)
    result_json = Column(JSON, nullable=True)
    verification_ref = Column(String, nullable=True)
    error = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)


class AgentDefinition(Base):
    """A reusable, user-owned Saker agent configuration."""

    __tablename__ = "agent_definitions"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=False, default="")
    instructions = Column(Text, nullable=False)
    model_mode = Column(String, nullable=False, default="auto")
    tools_json = Column(JSON, nullable=False, default=list)
    knowledge_json = Column(JSON, nullable=False, default=list)
    approval_required = Column(Integer, nullable=False, default=0)
    enabled = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class ResearchRunRecord(Base):
    """A durable, user-owned research investigation and its evidence."""

    __tablename__ = "research_runs"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    query = Column(Text, nullable=False)
    mode = Column(String, nullable=False, default="deep")
    status = Column(String, nullable=False, default="queued", index=True)
    progress = Column(Integer, nullable=False, default=0)
    search_queries_json = Column(JSON, nullable=False, default=list)
    sources_json = Column(JSON, nullable=False, default=list)
    evidence_json = Column(JSON, nullable=False, default=list)
    contradictions_json = Column(JSON, nullable=False, default=list)
    report_markdown = Column(Text, nullable=False, default="")
    warnings_json = Column(JSON, nullable=False, default=list)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )
    completed_at = Column(DateTime, nullable=True)


class EditableArtifact(Base):
    """A durable user-editable Saker deliverable."""

    __tablename__ = "editable_artifacts"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=True, index=True)
    title = Column(String, nullable=False)
    kind = Column(String, nullable=False, default="document", index=True)
    content = Column(Text, nullable=False, default="")
    current_version = Column(Integer, nullable=False, default=1)
    share_token = Column(String(64), nullable=True, unique=True, index=True)  # a shared page: /p/<token>
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )


class ArtifactComment(Base):
    """A comment on an artifact, optionally on a quoted part. Saker can answer, and change the artifact, from one."""

    __tablename__ = "artifact_comments"

    id = Column(String(32), primary_key=True)
    artifact_id = Column(String, ForeignKey("editable_artifacts.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)  # the artifact's owner
    parent_id = Column(String(32), nullable=True, index=True)  # a reply in a thread
    author = Column(String(16), nullable=False, default="person")  # person | saker
    quote = Column(Text, nullable=False, default="")
    body = Column(Text, nullable=False)
    version = Column(Integer, nullable=True)  # the artifact's version when written
    resolved = Column(Boolean, nullable=False, default=False)
    job_id = Column(String, nullable=True)  # the task Saker started for this comment
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class PageData(Base):
    """What a page artifact saved with window.saker.storage (like Claude's artifact storage)."""

    __tablename__ = "page_data"

    artifact_id = Column(String, ForeignKey("editable_artifacts.id", ondelete="CASCADE"), primary_key=True)
    key = Column(String(200), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class FinanceCalculationRecord(Base):
    """Shared, owner-scoped snapshots of audited deterministic calculations."""

    __tablename__ = "finance_calculation_records"

    id = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    analysis_type = Column(String, nullable=False, index=True)
    record_json = Column(JSON, nullable=False)
    report_markdown = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class EditableArtifactVersion(Base):
    __tablename__ = "editable_artifact_versions"
    __table_args__ = (UniqueConstraint("artifact_id", "version", name="uq_editable_artifact_version"),)

    id = Column(String, primary_key=True)
    artifact_id = Column(String, ForeignKey("editable_artifacts.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    version = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class NewsStory(Base):
    """Source-attributed RSS/Atom headline; never model-generated news."""

    __tablename__ = "news_stories"

    id = Column(String(64), primary_key=True)
    canonical_url = Column(String(2048), nullable=False, unique=True)
    title = Column(String(500), nullable=False)
    summary = Column(Text, nullable=False, default="")
    source_name = Column(String(160), nullable=False, index=True)
    feed_url = Column(String(2048), nullable=False)
    category = Column(String(80), nullable=False, default="top", index=True)
    cluster_key = Column(String(64), nullable=False, index=True)
    published_at = Column(DateTime, nullable=True, index=True)
    first_seen_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    last_seen_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


class FinanceCompanyEntity(Base):
    """Identity confirmed by a configured Finance company-data provider."""

    __tablename__ = "finance_company_entities"
    symbol = Column(String(32), primary_key=True)
    name = Column(String(300), nullable=False)
    provider = Column(String(120), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class NewsStoryCompanyMention(Base):
    """Potential company mention in sourced publisher text; no causal claim."""

    __tablename__ = "news_story_company_mentions"
    story_id = Column(String(64), ForeignKey("news_stories.id", ondelete="CASCADE"), primary_key=True)
    symbol = Column(String(32), ForeignKey("finance_company_entities.symbol", ondelete="CASCADE"), primary_key=True)
    match_reason = Column(String(20), nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)


class NewsStoryRevision(Base):
    """Publisher-attributed observation when a stored story first appears or changes."""

    __tablename__ = "news_story_revisions"

    id = Column(String(64), primary_key=True)
    story_id = Column(String(64), ForeignKey("news_stories.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(500), nullable=False)
    summary = Column(Text, nullable=False, default="")
    source_name = Column(String(160), nullable=False)
    feed_url = Column(String(2048), nullable=False)
    published_at = Column(DateTime(), nullable=True)
    observed_at = Column(DateTime(), nullable=False, index=True)


class NewsSavedStory(Base):
    __tablename__ = "news_saved_stories"
    __table_args__ = (UniqueConstraint("username", "story_id", name="uq_news_saved_owner_story"),)

    id = Column(String(64), primary_key=True)
    username = Column(String, nullable=False, index=True)
    story_id = Column(String(64), ForeignKey("news_stories.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class NewsFeedState(Base):
    __tablename__ = "news_feed_states"

    id = Column(String(64), primary_key=True)
    source_name = Column(String(160), nullable=False)
    feed_url = Column(String(2048), nullable=False)
    category = Column(String(80), nullable=False, default="top")
    last_checked_at = Column(DateTime, nullable=True)
    last_success_at = Column(DateTime, nullable=True)
    last_error_type = Column(String(120), nullable=True)
    story_count = Column(Integer, nullable=False, default=0)


class NewsAlert(Base):
    __tablename__ = "news_alerts"

    id = Column(String(64), primary_key=True)
    username = Column(String, nullable=False, index=True)
    keyword = Column(String(120), nullable=False)
    category = Column(String(80), nullable=True)
    enabled = Column(Integer, nullable=False, default=1)
    last_triggered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class NewsAlertEvent(Base):
    __tablename__ = "news_alert_events"
    __table_args__ = (UniqueConstraint("alert_id", "story_id", name="uq_news_alert_story"),)

    id = Column(String(64), primary_key=True)
    alert_id = Column(String(64), ForeignKey("news_alerts.id", ondelete="CASCADE"), nullable=False, index=True)
    story_id = Column(String(64), ForeignKey("news_stories.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class MapTrip(Base):
    """Owner-scoped Trip made from user-supplied coordinates, not temporary provider results."""

    __tablename__ = "map_trips"

    id = Column(String(64), primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    mode = Column(String(24), nullable=False)
    stops_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class MapLayer(Base):
    """Bounded, user-uploaded GeoJSON layer scoped to an owned Hub."""

    __tablename__ = "map_layers"

    id = Column(String(64), primary_key=True)
    username = Column(String, nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    geojson_json = Column(JSON, nullable=False)
    feature_count = Column(Integer, nullable=False)
    bbox_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class RuntimeHeartbeat(Base):
    """Last observed state of a worker or scheduler process."""

    __tablename__ = "runtime_heartbeats"

    id = Column(String(64), primary_key=True)
    role = Column(String(32), nullable=False, index=True)
    started_at = Column(DateTime, nullable=False)
    observed_at = Column(DateTime, nullable=False, index=True)
    phase = Column(String(32), nullable=False)
    cycles = Column(Integer, nullable=False, default=0)
    last_error_type = Column(String(120), nullable=True)



class CarePlan(Base):
    """Saker Care for one project: Saker keeps researching and brings ideas to make it better."""
    __tablename__ = "care_plans"
    id = Column(String(32), primary_key=True)
    username = Column(String, ForeignKey("users.username"), nullable=False, index=True)
    project_id = Column(String(64), nullable=False, index=True)  # a project can have several Guardians
    name = Column(String(120), nullable=False, default="Saker Care", server_default="Saker Care")
    kind = Column(String(32), nullable=False, default="general", server_default="general")  # website | growth | social | general
    assets_json = Column(JSON, nullable=True)  # the sites and pages it looks after: [{"url", "label"}]
    checks_json = Column(JSON, nullable=True)  # recent measurements, newest last (see services/guardian_checks.py)
    last_check_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_report_at = Column(DateTime(timezone=True), nullable=True)  # the weekly report
    enabled = Column(Boolean, nullable=False, default=True, server_default=sa_true())
    about = Column(Text, nullable=False, default="")  # what it is: website, social pages, business, repo, audience
    goals = Column(Text, nullable=False, default="")  # what "better" means to them
    cadence = Column(String(16), nullable=False, default="weekly")  # daily | weekly | monthly
    auto_apply = Column(Boolean, nullable=False, default=False, server_default=sa_false())  # safe, reversible ideas only
    next_run_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    last_job_id = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class CareIdea(Base):
    """One idea Saker brings: why, the evidence, an example, and the task to do it once approved."""
    __tablename__ = "care_ideas"
    id = Column(String(32), primary_key=True)
    plan_id = Column(String(32), ForeignKey("care_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, ForeignKey("users.username"), nullable=False, index=True)
    project_id = Column(String(64), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    why = Column(Text, nullable=False, default="")
    example = Column(Text, nullable=False, default="")
    evidence_json = Column(JSON, nullable=False, default=list)
    action = Column(Text, nullable=False, default="")
    impact = Column(String(16), nullable=False, default="medium")
    effort = Column(String(16), nullable=False, default="medium")
    safe = Column(Boolean, nullable=False, default=False, server_default=sa_false())
    status = Column(String(16), nullable=False, default="new", index=True)  # new | approved | dismissed | later | auto | undone | rolled_back
    note = Column(Text, nullable=True)  # the person's changes or reason
    job_id = Column(String(64), nullable=True)
    source_job_id = Column(String(64), nullable=True)
    baseline_json = Column(JSON, nullable=True)  # the measurements when it was approved
    result_json = Column(JSON, nullable=True)  # the measurements after its task finished, and what changed
    measured_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)


class ChromeDevice(Base):
    """A Chrome browser linked with the Saker for Chrome extension (one row per browser).

    Pairing: Settings shows a one-time code (code_hash, expires in 10 minutes); the extension trades it for a device
    token (token_hash). Only hashes are stored."""
    __tablename__ = "chrome_devices"
    id = Column(String(32), primary_key=True)
    username = Column(String, ForeignKey("users.username"), nullable=False, index=True)
    name = Column(String(120), nullable=False, default="Chrome")
    # "chrome" (the extension) or "pc" (Saker for desktop letting Saker use the computer's screen, mouse and keyboard)
    kind = Column(String(16), nullable=False, default="chrome", server_default="chrome")
    code_hash = Column(String(64), nullable=True, index=True)
    code_expires_at = Column(DateTime(timezone=True), nullable=True)
    token_hash = Column(String(64), nullable=True, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    last_seen_at = Column(DateTime(timezone=True), nullable=True)


class ChromeCommand(Base):
    """One step for the person's Chrome (open, read, click, type…), waiting for the extension to pick it up."""
    __tablename__ = "chrome_commands"
    id = Column(String(32), primary_key=True)
    device_id = Column(String(32), ForeignKey("chrome_devices.id", ondelete="CASCADE"), nullable=False, index=True)
    username = Column(String, ForeignKey("users.username"), nullable=False)
    action = Column(String(24), nullable=False)
    args_json = Column(JSON, nullable=False, default=dict)
    status = Column(String(16), nullable=False, default="queued", index=True)  # queued, sent, done, error
    result_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    done_at = Column(DateTime(timezone=True), nullable=True)


class SlackInstall(Base):
    """Saker added to a Slack workspace ("Add to Slack" in Settings). The bot token is stored encrypted."""
    __tablename__ = "slack_installs"
    id = Column(String(32), primary_key=True)
    team_id = Column(String(32), nullable=False, unique=True)
    team_name = Column(String(200), nullable=False, default="Slack")
    bot_user_id = Column(String(32), nullable=False)
    bot_token = Column(Text, nullable=False)
    username = Column(String, ForeignKey("users.username"), nullable=False, index=True)  # who added it
    project_id = Column(String, nullable=True)  # where Slack tasks go; the installer's latest project when empty
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class SlackLink(Base):
    """A Slack person linked to their Saker account: their mentions run as Saker tasks on their own plan."""
    __tablename__ = "slack_links"
    __table_args__ = (UniqueConstraint("team_id", "slack_user_id", name="uq_slack_link_user"),)
    id = Column(String(32), primary_key=True)
    team_id = Column(String(32), nullable=False, index=True)
    slack_user_id = Column(String(32), nullable=False)
    username = Column(String, ForeignKey("users.username"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class SlackThread(Base):
    """A Slack thread Saker is working in: one Saker task, replies posted back in the thread."""
    __tablename__ = "slack_threads"
    __table_args__ = (UniqueConstraint("team_id", "channel", "thread_ts", name="uq_slack_thread"),)
    id = Column(String(32), primary_key=True)
    team_id = Column(String(32), nullable=False, index=True)
    channel = Column(String(32), nullable=False)
    thread_ts = Column(String(32), nullable=False)
    job_id = Column(String, nullable=False, index=True)
    username = Column(String, nullable=False, index=True)
    asked_ts = Column(String(32), nullable=True)  # the message Saker is answering now; empty once answered
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
