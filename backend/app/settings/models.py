"""Persistent model provider configuration.

The desktop/local first version stores provider API keys in the local SQLite
database. The API never returns the raw key; production deployments should move
keys to environment variables or a secret manager and keep this table for
non-secret provider metadata only.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, JSONType
from app.skills.models import utcnow


def new_uuid() -> str:
    return str(uuid.uuid4())


class ModelProvider(Base):
    __tablename__ = "model_providers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    vendor: Mapped[str] = mapped_column(String(50), default="openai_compatible", nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="direct", nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    api_key: Mapped[str] = mapped_column(Text, default="", nullable=False)
    default_model: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    metadata_json: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
