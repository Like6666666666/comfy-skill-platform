"""FastAPI router for Skills, Jobs and audit logs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query

from .deps import get_skill_service
from .schemas import (
    AuditRead,
    DependencyReport,
    InvokeRequest,
    JobRead,
    JobResultResponse,
    JobSubmitResponse,
    SkillCreate,
    SkillRead,
    SkillUpdate,
    WorkflowImportRequest,
)
from .service import SkillService

router = APIRouter(prefix="/api/v1", tags=["skills"])


def _job_result(job) -> JobResultResponse:
    return JobResultResponse(
        job_id=job.id,
        skill_id=job.skill_id,
        status=job.status,
        outputs=job.outputs or [],
        error=job.error,
    )


@router.post("/skills", response_model=SkillRead, status_code=201)
async def create_skill(
    payload: SkillCreate,
    service: SkillService = Depends(get_skill_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    return service.create_skill(payload, actor_id=actor_id, request_id=request_id)


@router.get("/skills", response_model=list[SkillRead])
async def list_skills(
    enabled_only: bool = False,
    service: SkillService = Depends(get_skill_service),
):
    return service.list_skills(enabled_only=enabled_only)


@router.post("/skills/import-workflow", response_model=SkillRead, status_code=201)
async def import_workflow(
    payload: WorkflowImportRequest,
    service: SkillService = Depends(get_skill_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    return service.import_workflow(payload, actor_id=actor_id, request_id=request_id)


@router.get("/skills/{skill_id}", response_model=SkillRead)
async def get_skill(skill_id: str, service: SkillService = Depends(get_skill_service)):
    return service.get_skill(skill_id)


@router.put("/skills/{skill_id}", response_model=SkillRead)
async def update_skill(
    skill_id: str,
    payload: SkillUpdate,
    service: SkillService = Depends(get_skill_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    return service.update_skill(skill_id, payload, actor_id=actor_id, request_id=request_id)


@router.delete("/skills/{skill_id}", status_code=204)
async def delete_skill(
    skill_id: str,
    service: SkillService = Depends(get_skill_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    service.delete_skill(skill_id, actor_id=actor_id, request_id=request_id)


@router.post("/skills/{skill_id}/invoke", response_model=JobResultResponse)
async def invoke_skill(
    skill_id: str,
    payload: InvokeRequest,
    service: SkillService = Depends(get_skill_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    job = await service.invoke_job(
        skill_id,
        payload.args,
        actor_id=actor_id or payload.actor_id,
        server_id=payload.server_id,
        timeout=payload.timeout,
        idempotency_key=payload.idempotency_key,
        request_id=request_id,
    )
    return _job_result(job)


@router.post("/skills/{skill_id}/submit", response_model=JobSubmitResponse, status_code=202)
async def submit_skill(
    skill_id: str,
    payload: InvokeRequest,
    service: SkillService = Depends(get_skill_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    job = service.submit_job(
        skill_id,
        payload.args,
        actor_id=actor_id or payload.actor_id,
        server_id=payload.server_id,
        timeout=payload.timeout,
        idempotency_key=payload.idempotency_key,
        request_id=request_id,
    )
    return JobSubmitResponse(job_id=job.id, skill_id=job.skill_id, status=job.status)


@router.get("/skills/{skill_id}/dependencies", response_model=DependencyReport)
async def check_dependencies(skill_id: str, service: SkillService = Depends(get_skill_service)):
    return await service.check_dependencies(skill_id)


@router.get("/jobs", response_model=list[JobRead])
async def list_jobs(
    skill_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    service: SkillService = Depends(get_skill_service),
):
    return service.list_jobs(skill_id=skill_id, status=status, limit=limit)


@router.get("/jobs/{job_id}", response_model=JobRead)
async def get_job(job_id: str, service: SkillService = Depends(get_skill_service)):
    return service.get_job(job_id)


@router.post("/jobs/{job_id}/cancel", response_model=JobRead)
async def cancel_job(
    job_id: str,
    service: SkillService = Depends(get_skill_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    return service.cancel_job(job_id, actor_id=actor_id, request_id=request_id)


@router.get("/audit-logs", response_model=list[AuditRead])
async def list_audit_logs(
    skill_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    service: SkillService = Depends(get_skill_service),
):
    return service.list_audit_logs(skill_id=skill_id, limit=limit)
