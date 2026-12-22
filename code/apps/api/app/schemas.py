from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.models import AgentSurface, AgentTaskStatus, PlanTier


def _auto_model(task: str):
    """Field validator: turn the "auto" model choice into a real model when the request arrives."""

    def check(value: str) -> str:
        from app.ai.registry import resolve_model_id

        return resolve_model_id(value, task)

    return check


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[-1]:
        raise ValueError("Invalid email address")
    if len(email) > 320:
        raise ValueError("Email too long")
    return email


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _normalize_email(value)


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _normalize_email(value)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    email_verified: bool
    plan: PlanTier
    # Accounts without a paid plan are on a short trial (see services/plans.py).
    trial_ends_at: datetime | None = None
    trial_active: bool = False

    model_config = {"from_attributes": True}


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""


class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    default_branch: str
    github_repo: str | None
    github_branch: str | None
    local_path: str | None = None
    parent_project_id: uuid.UUID | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class FileWriteRequest(BaseModel):
    path: str
    content: str


class MkdirRequest(BaseModel):
    path: str = Field(min_length=1, max_length=500)


class RenameRequest(BaseModel):
    from_path: str = Field(min_length=1, max_length=500)
    to_path: str = Field(min_length=1, max_length=500)


class ExecuteRequest(BaseModel):
    command: str = Field(min_length=1, max_length=2000)
    approved: bool = False


class FileSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=50, ge=1, le=200)


class FindRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    case: bool = False
    word: bool = False
    regex: bool = False
    include: str = Field(default="", max_length=500)
    exclude: str = Field(default="", max_length=500)


class ReplaceRequest(FindRequest):
    replacement: str = Field(default="", max_length=5000)
    paths: list[str] = Field(min_length=1, max_length=500)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    project_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    model_id: str = "auto"
    surface: AgentSurface = AgentSurface.ide
    selection: str | None = None
    open_files: list[str] = Field(default_factory=list)
    mentions: list[str] = Field(default_factory=list)
    attachments: list[str] = Field(default_factory=list)
    mode: str | None = None
    effort: Literal["low", "medium", "high", "max"] = "medium"

    _model = field_validator("model_id")(_auto_model("agent"))


class InlineEditRequest(BaseModel):
    project_id: uuid.UUID
    path: str
    instruction: str = Field(min_length=1)
    selection: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    # The file as it is in the editor, when it has changes that aren't saved yet.
    content: str | None = Field(default=None, max_length=2_000_000)
    model_id: str = "auto"
    apply: bool = False

    _model = field_validator("model_id")(_auto_model("routine"))


class InlineCompleteRequest(BaseModel):
    """Tab / ghost-text fill-in-the-middle completion."""

    project_id: uuid.UUID
    path: str
    prefix: str = Field(default="", max_length=12000)
    suffix: str = Field(default="", max_length=8000)
    model_id: str = "auto"
    max_tokens: int = Field(default=180, ge=16, le=512)

    _model = field_validator("model_id")(_auto_model("routine"))


class AgentTaskCreate(BaseModel):
    project_id: uuid.UUID
    goal: str = Field(min_length=1)
    model_id: str = "auto"
    surface: AgentSurface = AgentSurface.agent
    context: dict[str, Any] = Field(default_factory=dict)
    approve_dangerous: bool = False

    _model = field_validator("model_id")(_auto_model("agent"))


class AgentTaskOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    surface: AgentSurface
    goal: str
    status: AgentTaskStatus
    model_id: str
    plan: dict[str, Any]
    result: dict[str, Any]
    error: str | None
    tokens_in: int
    tokens_out: int
    cost_micros: int
    cloud: bool = True
    attempt: int = 0
    worker_id: str | None = None
    pause_requested: bool = False
    cancel_requested: bool = False
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AgentEventOut(BaseModel):
    id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class ApprovalRequest(BaseModel):
    approved: bool
    note: str = ""


class ModelInfo(BaseModel):
    id: str
    provider: str
    name: str
    roles: list[str]
    configured: bool
    capabilities: list[str]


class UsageSummary(BaseModel):
    plan: PlanTier
    tokens_in: int
    tokens_out: int
    cost_micros: int
    limits: dict[str, int]


class CheckoutRequest(BaseModel):
    plan: Literal["key", "pro", "max", "ultra", "team", "enterprise"]
    interval: Literal["month", "year"] = "month"


class PasswordResetRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _normalize_email(value)


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
