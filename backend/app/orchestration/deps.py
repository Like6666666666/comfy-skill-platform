"""FastAPI dependencies for orchestration services."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.deps import get_db
from app.orchestration.audit import UnifiedAuditService
from app.orchestration.auth_service import AuthService
from app.orchestration.events import JobEventService
from app.orchestration.jobs import UnifiedJobService
from app.orchestration.servers import ServerService
from app.orchestration.workflows import WorkflowService
from app.skills.deps import get_skill_service, get_storage
from app.skills.service import SkillService
from app.skills.storage import WorkflowStorage


def get_auth_service(session: Session = Depends(get_db)) -> AuthService:
    return AuthService(session)


def get_workflow_service(
    session: Session = Depends(get_db),
    storage: WorkflowStorage = Depends(get_storage),
) -> WorkflowService:
    return WorkflowService(session, storage)


def get_server_service(session: Session = Depends(get_db)) -> ServerService:
    return ServerService(session)


def get_audit_service(session: Session = Depends(get_db)) -> UnifiedAuditService:
    return UnifiedAuditService(session)


def get_job_event_service(session: Session = Depends(get_db)) -> JobEventService:
    return JobEventService(session)


def get_unified_job_service(
    session: Session = Depends(get_db),
    skill_service: SkillService = Depends(get_skill_service),
    event_service: JobEventService = Depends(get_job_event_service),
) -> UnifiedJobService:
    return UnifiedJobService(session, skill_service, event_service)
