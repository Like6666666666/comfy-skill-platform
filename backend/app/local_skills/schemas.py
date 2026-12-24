"""Schemas for local Skill packages."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LocalSkillRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    version: str
    source_filename: str
    manifest: dict[str, Any] = Field(alias="manifest_json")
    skill_markdown: str
    workflow: dict[str, Any] | None = Field(default=None, alias="workflow_json")
    has_workflow: bool
    enabled: bool
    created_at: datetime
    updated_at: datetime


class LocalSkillEnabledUpdate(BaseModel):
    enabled: bool
