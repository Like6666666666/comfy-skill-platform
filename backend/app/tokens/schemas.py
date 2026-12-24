"""Pydantic schemas for token management and LLM proxy."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    subject_type: Literal["agent", "skill", "environment", "other"] = "other"
    subject_id: str = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=1, max_length=500)
    gateway_credential_ref: str | None = Field(default=None, max_length=200)
    quota_limit: int | None = Field(default=None, ge=0)
    expires_at: datetime | None = None


class TokenRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    subject_type: str
    subject_id: str
    purpose: str
    token_prefix: str
    gateway_credential_ref: str | None = None
    quota_limit: int | None = None
    used_quota: int
    used_tokens: int
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None
    created_by: str | None = None
    created_at: datetime


class TokenIssueResult(TokenRead):
    # Plaintext is returned exactly once, immediately after creation.
    token: str


class TokenUsageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    token_id: str | None = None
    token_prefix: str | None = None
    subject_type: str | None = None
    subject_id: str | None = None
    purpose: str | None = None
    model: str
    endpoint: str
    status: str
    http_status: int | None = None
    latency_ms: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    request_id: str | None = None
    created_at: datetime


class ChatCompletionRequest(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    messages: list[dict[str, Any]] = Field(min_length=1)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1)
    stream: bool = False

    model_config = ConfigDict(extra="allow")

    def to_gateway_payload(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True)


class GatewayHealthResponse(BaseModel):
    status: str
    models: int | None = None
