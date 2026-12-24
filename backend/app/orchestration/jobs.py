"""Unified job submission, query, cancellation and SSE event stream."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.orm import Session

from app.orchestration.errors import NotFoundError, ValidationError
from app.orchestration.events import JobEventService
from app.orchestration.models import Workflow
from app.orchestration.schemas import JobSubmitRequest
from app.skills.models import Job
from app.skills.service import SkillService

TERMINAL_STATUSES = {"succeeded", "failed", "canceled", "timeout"}


class UnifiedJobService:
    def __init__(
        self,
        session: Session,
        skill_service: SkillService,
        event_service: JobEventService,
    ) -> None:
        self.session = session
        self.skill_service = skill_service
        self.event_service = event_service

    def submit(
        self,
        payload: JobSubmitRequest,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> Job:
        skill_id = payload.skill_id
        if payload.workflow_id:
            workflow = self.session.get(Workflow, payload.workflow_id)
            if workflow is None:
                raise NotFoundError(f"Workflow not found: {payload.workflow_id}")
            skill_id = skill_id or workflow.skill_id
        if not skill_id:
            raise ValidationError("skill_id or a workflow with skill_id is required")

        return self.skill_service.submit_job(
            skill_id,
            payload.args,
            actor_id=actor_id,
            server_id=payload.server_id,
            timeout=payload.timeout,
            idempotency_key=payload.idempotency_key,
            request_id=request_id,
            ip=ip,
        )

    def get(self, job_id: str) -> Job:
        return self.skill_service.get_job(job_id)

    def list(self, *, status: str | None = None, limit: int = 100) -> list[Job]:
        return self.skill_service.list_jobs(status=status, limit=limit)

    def cancel(self, job_id: str, *, actor_id: str | None = None, request_id: str | None = None) -> Job:
        return self.skill_service.cancel_job(job_id, actor_id=actor_id, request_id=request_id)

    def list_events(self, job_id: str, *, after_id: str | None = None, limit: int = 200):
        self.get(job_id)
        return self.event_service.list_events(job_id, after_id=after_id, limit=limit)

    async def stream_events(self, job_id: str, *, after_id: str | None = None) -> AsyncIterator[str]:
        self.get(job_id)
        last_id = after_id
        while True:
            events = self.event_service.list_events(job_id, after_id=last_id, limit=100)
            for event in events:
                last_id = event.id
                data = {
                    "id": event.id,
                    "job_id": event.job_id,
                    "event_type": event.event_type,
                    "status": event.status,
                    "message": event.message,
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat() if event.created_at else None,
                }
                yield f"id: {event.id}\nevent: {event.event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

            job = self.get(job_id)
            if job.status in TERMINAL_STATUSES:
                yield f"event: terminal\ndata: {json.dumps({'job_id': job.id, 'status': job.status})}\n\n"
                break
            await asyncio.sleep(0.5)
