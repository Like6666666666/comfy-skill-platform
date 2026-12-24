"""Schemas for the conversational AI assistant."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AssistantChatMessage(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    history: list[AssistantChatMessage] = Field(default_factory=list)
    provider_id: str | None = None
    server_id: str | None = None
    local_skill_ids: list[str] = Field(default_factory=list)
    model: str | None = None
    temperature: float = Field(default=0.7, ge=0, le=2)


class AssistantToolEvent(BaseModel):
    name: str
    status: Literal["success", "error", "running"]
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class AssistantOutput(BaseModel):
    asset_id: str
    url: str
    filename: str
    content_type: str
    size_bytes: int


class AssistantChatResponse(BaseModel):
    reply: str
    provider_id: str
    provider_name: str
    model: str
    tool_events: list[AssistantToolEvent] = Field(default_factory=list)
    outputs: list[AssistantOutput] = Field(default_factory=list)
