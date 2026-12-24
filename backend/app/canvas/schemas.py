"""Schemas for the canvas quick-generation API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CanvasGenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    negative_prompt: str = Field(default="", max_length=2000)
    provider_id: str | None = None
    server_id: str | None = None
    skill_id: str | None = None
    model: str | None = None
    width: int = Field(default=1024, ge=64, le=4096)
    height: int = Field(default=1024, ge=64, le=4096)
    steps: int = Field(default=24, ge=1, le=150)
    cfg: float = Field(default=7.0, ge=0, le=30)
    seed: int | None = Field(default=None, ge=0)
    timeout: float = Field(default=300.0, ge=10, le=1800)
    optimize_prompt: bool = True


class CanvasOutput(BaseModel):
    asset_id: str
    url: str
    filename: str
    content_type: str
    size_bytes: int
    width: int | None = None
    height: int | None = None


class CanvasGenerateResponse(BaseModel):
    request_id: str
    status: str = "succeeded"
    original_prompt: str
    final_prompt: str
    negative_prompt: str
    provider_id: str | None = None
    provider_name: str | None = None
    model: str | None = None
    optimized_by_model: bool = False
    enhance_note: str | None = None
    server_id: str
    server_name: str
    skill_id: str | None = None
    skill_name: str | None = None
    workflow_source: str
    checkpoint: str | None = None
    seed: int
    width: int
    height: int
    elapsed_seconds: float
    outputs: list[CanvasOutput] = Field(default_factory=list)
    workflow_preview: dict[str, Any] | None = None