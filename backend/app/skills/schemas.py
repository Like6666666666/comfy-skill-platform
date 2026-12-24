"""Pydantic schemas for Skill API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SkillCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    workflow_path: str | None = Field(default=None, max_length=500)
    args_schema: dict[str, Any]
    defaults: dict[str, Any] = Field(default_factory=dict)
    parameter_mapping: dict[str, Any] | None = None
    runtime_type: Literal["mock", "comfy_api", "cli"] = "mock"
    server_id: str | None = Field(default=None, max_length=36)
    timeout: int = Field(default=300, ge=1, le=3600)
    max_concurrency: int = Field(default=1, ge=1, le=100)
    enabled: bool = True
    created_by: str | None = Field(default=None, max_length=100)


class SkillUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    workflow_path: str | None = Field(default=None, max_length=500)
    args_schema: dict[str, Any] | None = None
    defaults: dict[str, Any] | None = None
    parameter_mapping: dict[str, Any] | None = None
    runtime_type: Literal["mock", "comfy_api", "cli"] | None = None
    server_id: str | None = Field(default=None, max_length=36)
    timeout: int | None = Field(default=None, ge=1, le=3600)
    max_concurrency: int | None = Field(default=None, ge=1, le=100)
    enabled: bool | None = None


class SkillRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    workflow_path: str | None
    args_schema: dict[str, Any]
    defaults: dict[str, Any]
    parameter_mapping: dict[str, Any] | None
    runtime_type: str
    server_id: str | None
    timeout: int
    max_concurrency: int
    enabled: bool
    version: int
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class WorkflowImportRequest(SkillCreate):
    workflow: dict[str, Any]


class InvokeRequest(BaseModel):
    args: dict[str, Any] = Field(default_factory=dict)
    server_id: str | None = Field(default=None, max_length=36)
    timeout: int | None = Field(default=None, ge=1, le=3600)
    idempotency_key: str | None = Field(default=None, max_length=200)
    actor_id: str | None = Field(default=None, max_length=100)


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    skill_id: str
    status: str
    input_args: dict[str, Any]
    normalized_args: dict[str, Any]
    outputs: list[Any]
    error: dict[str, Any] | None
    external_job_id: str | None
    server_id: str | None
    attempt: int
    max_attempts: int
    retry_count: int
    actor_id: str | None
    cancel_requested: bool
    timeout_seconds: int
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobSubmitResponse(BaseModel):
    job_id: str
    skill_id: str
    status: str


class JobResultResponse(BaseModel):
    job_id: str
    skill_id: str
    status: str
    outputs: list[Any] = Field(default_factory=list)
    error: dict[str, Any] | None = None


class AuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    actor_type: str
    actor_id: str | None
    skill_id: str | None
    job_id: str | None
    action: str
    args_summary: dict[str, Any]
    status: str
    error_code: str | None
    request_id: str | None
    ip: str | None
    created_at: datetime


class DependencyReport(BaseModel):
    skill_id: str
    status: Literal["available", "missing", "unknown"]
    required_models: list[str] = Field(default_factory=list)
    required_nodes: list[str] = Field(default_factory=list)
    custom_nodes: list[str] = Field(default_factory=list)
    available_models: list[str] = Field(default_factory=list)
    available_nodes: list[str] = Field(default_factory=list)
    missing_models: list[str] = Field(default_factory=list)
    missing_nodes: list[str] = Field(default_factory=list)
    message: str = ""
