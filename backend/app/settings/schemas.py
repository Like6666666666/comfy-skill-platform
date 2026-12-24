"""Pydantic schemas for model provider settings."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    vendor: Literal["deepseek", "volcengine", "bailian", "openai_compatible", "newapi", "custom"] = "openai_compatible"
    mode: Literal["direct", "gateway"] = "direct"
    base_url: str = Field(min_length=1, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    default_model: str = Field(default="", max_length=200)
    is_default: bool = False
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    vendor: Literal["deepseek", "volcengine", "bailian", "openai_compatible", "newapi", "custom"] | None = None
    mode: Literal["direct", "gateway"] | None = None
    base_url: str | None = Field(default=None, min_length=1, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    default_model: str | None = Field(default=None, max_length=200)
    is_default: bool | None = None
    enabled: bool | None = None
    metadata: dict[str, Any] | None = None


class ProviderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    vendor: str
    mode: str
    base_url: str
    api_key_masked: str
    has_api_key: bool
    default_model: str
    is_default: bool
    enabled: bool
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ProviderTestResult(BaseModel):
    ok: bool
    status: str
    latency_ms: float | None = None
    models: list[str] = Field(default_factory=list)
    message: str = ""
