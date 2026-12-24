"""Unified job routes and SSE event stream."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.orchestration.auth import Principal, get_current_principal
from app.orchestration.deps import get_unified_job_service
from app.orchestration.schemas import JobEventRead, JobSubmitRequest
from app.orchestration.jobs import UnifiedJobService
from app.skills.schemas import JobRead

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.post("", response_model=JobRead, status_code=202)
async def submit_job(
    payload: JobSubmitRequest,
    request: Request,
    service: UnifiedJobService = Depends(get_unified_job_service),
    principal: Principal = Depends(get_current_principal),
):
    return service.submit(
        payload,
        actor_id=principal.user_id,
        request_id=getattr(request.state, "request_id", None),
        ip=request.client.host if request.client else None,
    )


@router.get("", response_model=list[JobRead])
async def list_jobs(
    status: str | None = None,
    limit: int = 100,
    service: UnifiedJobService = Depends(get_unified_job_service),
):
    return service.list(status=status, limit=limit)


@router.get("/{job_id}", response_model=JobRead)
async def get_job(job_id: str, service: UnifiedJobService = Depends(get_unified_job_service)):
    return service.get(job_id)


@router.post("/{job_id}/cancel", response_model=JobRead)
async def cancel_job(
    job_id: str,
    request: Request,
    service: UnifiedJobService = Depends(get_unified_job_service),
    principal: Principal = Depends(get_current_principal),
):
    return service.cancel(
        job_id,
        actor_id=principal.user_id,
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{job_id}/events", response_model=list[JobEventRead])
async def list_job_events(
    job_id: str,
    after_id: str | None = None,
    limit: int = 200,
    service: UnifiedJobService = Depends(get_unified_job_service),
):
    return service.list_events(job_id, after_id=after_id, limit=limit)


@router.get("/{job_id}/events/stream")
async def stream_job_events(
    job_id: str,
    after_id: str | None = None,
    service: UnifiedJobService = Depends(get_unified_job_service),
):
    async def event_generator():
        async for event in service.stream_events(job_id, after_id=after_id):
            yield event

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
