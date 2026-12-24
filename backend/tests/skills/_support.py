from __future__ import annotations

import tempfile
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.skills.audit import AuditService
from app.skills.executor import MockSkillExecutor
from app.skills.service import SkillService
from app.skills.storage import WorkflowStorage
from app.skills.schemas import SkillCreate


def make_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def make_service(tmp_path: str | Path | None = None):
    temporary = tempfile.TemporaryDirectory() if tmp_path is None else None
    root = Path(tmp_path) if tmp_path is not None else Path(temporary.name)
    storage = WorkflowStorage(root / "workflows")
    factory = make_session_factory()
    session = factory()
    executor = MockSkillExecutor()
    audit = AuditService(session)
    service = SkillService(session, storage, executor, audit_service=audit)
    return service, factory, session, storage, executor, temporary


def sample_skill_payload(**overrides) -> SkillCreate:
    payload = {
        "name": "txt2img",
        "description": "Test text-to-image skill",
        "args_schema": {
            "type": "object",
            "required": ["prompt"],
            "properties": {
                "prompt": {"type": "string", "minLength": 1, "maxLength": 200},
                "width": {"type": "integer", "minimum": 256, "maximum": 2048},
                "height": {"type": "integer", "minimum": 256, "maximum": 2048},
                "api_key": {"type": "string", "maxLength": 200},
            },
        },
        "defaults": {"width": 512, "height": 512},
        "runtime_type": "mock",
        "timeout": 10,
        "max_concurrency": 2,
        "enabled": True,
    }
    payload.update(overrides)
    return SkillCreate(**payload)
