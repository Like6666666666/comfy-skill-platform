"""ORM model for imported local Skill packages."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, JSONType
from app.skills.models import utcnow


def new_uuid() -> str:
    return str(uuid.uuid4())


class LocalSkillPackage(Base):
    __tablename__ = "local_skill_packages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    version: Mapped[str] = mapped_column(String(50), default="0.1.0", nullable=False)
    source_filename: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    storage_dir: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    manifest_json: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    skill_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)
    workflow_json: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
