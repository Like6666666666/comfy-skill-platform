"""FastAPI dependency providers for the Skill layer."""

from __future__ import annotations

import os

from fastapi import Depends

from app.deps import get_db, get_engine, get_session_factory
from app.orchestration.events import JobEventService
from app.providers.comfy import ComfyClient, ComfyClientRouter, ConfigurationError
from app.providers.comfy.db_registry import SqlAlchemyServerRegistry
from app.skills.executor import CliSkillExecutor, MockSkillExecutor
from app.skills.service import SkillService
from app.skills.storage import WorkflowStorage
from app.tokens.credentials import EnvGatewayCredentialProvider

__all__ = [
    "get_db",
    "get_engine",
    "get_session_factory",
    "get_storage",
    "get_executor",
    "get_job_event_service",
    "get_skill_service",
]


def get_job_event_service(session=Depends(get_db)) -> JobEventService:
    return JobEventService(session)


def get_storage() -> WorkflowStorage:
    return WorkflowStorage(os.getenv("WORKFLOW_STORAGE_DIR", "./data/workflows"))


def get_executor(storage: WorkflowStorage = Depends(get_storage)):
    runtime = os.getenv("SKILL_EXECUTOR", "mock").strip().lower()
    if runtime == "mock":
        return MockSkillExecutor()
    if runtime == "cli":
        return CliSkillExecutor()
    if runtime == "comfy_api":
        # Environment variables provide the optional default server. Database
        # servers are resolved per Skill/job and take precedence when selected.
        default_client = None
        try:
            default_client = ComfyClient.from_env()
        except ConfigurationError:
            default_client = None

        registry = SqlAlchemyServerRegistry(get_session_factory())
        router = ComfyClientRouter(
            registry,
            default_client=default_client,
            secret_resolver=EnvGatewayCredentialProvider("COMFY_API_TOKEN"),
        )
        from app.skills.executor import ComfySkillExecutor

        return ComfySkillExecutor(router, storage)
    raise ValueError(f"Unsupported SKILL_EXECUTOR: {runtime}")


def get_skill_service(
    session=Depends(get_db),
    storage: WorkflowStorage = Depends(get_storage),
    executor=Depends(get_executor),
    event_service: JobEventService = Depends(get_job_event_service),
) -> SkillService:
    return SkillService(session, storage, executor, event_service=event_service)
