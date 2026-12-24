"""Pydantic schemas for unified orchestration API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=500)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: "UserRead"


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    role_id: str
    role_name: str = "viewer"
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=8, max_length=500)
    role: Literal["admin", "operator", "viewer"] = "viewer"


class ApiKeyCreate(BaseModel):
    user_id: str
    name: str = Field(min_length=1, max_length=200)
    scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None


class ApiKeyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    key_prefix: str
    name: str
    scopes: list[str]
    expires_at: datetime | None = None
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime


class ApiKeyCreated(ApiKeyRead):
    api_key: str


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    workflow: dict[str, Any]
    skill_id: str | None = None
    source: str = "import"


class WorkflowUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    workflow: dict[str, Any] | None = None
    skill_id: str | None = None


class WorkflowRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    workflow_json: dict[str, Any]
    workflow_path: str | None = None
    skill_id: str | None = None
    version: int
    source: str
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class ServerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    base_url: str = Field(min_length=1, max_length=500)
    credential_ref: str | None = None
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class ServerUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    credential_ref: str | None = None
    enabled: bool | None = None
    metadata: dict[str, Any] | None = None


class ServerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    base_url: str
    credential_ref: str | None = None
    enabled: bool
    status: str
    last_checked_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class ServerHealth(BaseModel):
    server_id: str
    healthy: bool
    status: str
    latency_ms: float | None = None
    checked_at: str | None = None
    error: dict[str, Any] | None = None


class JobSubmitRequest(BaseModel):
    skill_id: str | None = None
    workflow_id: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    server_id: str | None = None
    timeout: int | None = Field(default=None, ge=1, le=86400)
    idempotency_key: str | None = Field(default=None, max_length=200)


class JobEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_id: str
    event_type: str
    status: str
    message: str | None = None
    payload: dict[str, Any]
    actor_id: str | None = None
    created_at: datetime


class AuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    actor_type: str
    actor_id: str | None = None
    skill_id: str | None = None
    job_id: str | None = None
    action: str
    args_summary: dict[str, Any]
    status: str
    error_code: str | None = None
    request_id: str | None = None
    ip: str | None = None
    created_at: datetime


TokenResponse.model_rebuild()
