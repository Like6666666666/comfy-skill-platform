"""Skill application service: CRUD, validation, jobs and audit."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from jsonschema import Draft202012Validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .audit import AuditService
from .dependencies import DependencyService
from .errors import SkillNotFoundError, SkillTimeoutError, SkillValidationError
from .executor import ExecutionContext, SkillConcurrencyManager, SkillExecutor
from .models import AuditLog, Job, Skill
from .schemas import SkillCreate, SkillUpdate, WorkflowImportRequest
from .storage import WorkflowStorage
from .validation import validate_args, validate_defaults


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SkillService:
    def __init__(
        self,
        session: Session,
        storage: WorkflowStorage,
        executor: SkillExecutor,
        *,
        audit_service: AuditService | None = None,
        concurrency: SkillConcurrencyManager | None = None,
        dependency_service: DependencyService | None = None,
        event_service: Any | None = None,
    ) -> None:
        self.session = session
        self.storage = storage
        self.executor = executor
        self.audit = audit_service or AuditService(session)
        self.concurrency = concurrency or SkillConcurrencyManager()
        self.dependency_service = dependency_service or DependencyService(storage)
        self.event_service = event_service

    def _get_skill(self, skill_id: str) -> Skill:
        skill = self.session.get(Skill, skill_id)
        if skill is None:
            raise SkillNotFoundError(f"Skill not found: {skill_id}")
        return skill

    def _get_job(self, job_id: str) -> Job:
        job = self.session.get(Job, job_id)
        if job is None:
            raise SkillNotFoundError(f"Job not found: {job_id}")
        return job

    def get_job(self, job_id: str) -> Job:
        return self._get_job(job_id)

    def _record_job_event(
        self,
        job: Job,
        event_type: str,
        status: str,
        message: str | None = None,
        *,
        payload: dict[str, Any] | None = None,
        actor_id: str | None = None,
    ) -> None:
        if self.event_service is None:
            return
        self.event_service.record(
            job.id,
            event_type,
            status,
            message=message,
            payload=payload,
            actor_id=actor_id,
        )

    @staticmethod
    def _validate_schema_and_defaults(args_schema: dict[str, Any], defaults: dict[str, Any]) -> None:
        Draft202012Validator.check_schema(args_schema)
        validate_defaults(args_schema, defaults)

    def create_skill(
        self,
        data: SkillCreate,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> Skill:
        self._validate_schema_and_defaults(data.args_schema, data.defaults)
        payload = data.model_dump(exclude={"workflow", "created_by"})
        skill = Skill(**payload, created_by=actor_id or data.created_by)
        self.session.add(skill)
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise SkillValidationError("Skill name already exists") from exc
        self.session.refresh(skill)
        self.audit.record(
            action="skill.create",
            actor_id=actor_id,
            skill_id=skill.id,
            args={"name": skill.name, "runtime_type": skill.runtime_type, "server_id": skill.server_id},
            request_id=request_id,
            ip=ip,
        )
        return skill

    def list_skills(self, *, enabled_only: bool = False) -> list[Skill]:
        statement = select(Skill).order_by(Skill.created_at.desc())
        if enabled_only:
            statement = statement.where(Skill.enabled.is_(True))
        return list(self.session.scalars(statement).all())

    def get_skill(self, skill_id: str) -> Skill:
        return self._get_skill(skill_id)

    def update_skill(
        self,
        skill_id: str,
        data: SkillUpdate,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> Skill:
        skill = self._get_skill(skill_id)
        payload = data.model_dump(exclude_unset=True)
        if "args_schema" in payload or "defaults" in payload:
            self._validate_schema_and_defaults(
                payload.get("args_schema", skill.args_schema),
                payload.get("defaults", skill.defaults),
            )
        for key, value in payload.items():
            setattr(skill, key, value)
        skill.version += 1
        self.session.commit()
        self.session.refresh(skill)
        self.audit.record(
            action="skill.update",
            actor_id=actor_id,
            skill_id=skill.id,
            args={"updated_fields": sorted(payload.keys())},
            request_id=request_id,
            ip=ip,
        )
        return skill

    def delete_skill(
        self,
        skill_id: str,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> None:
        skill = self._get_skill(skill_id)
        if skill.workflow_path:
            try:
                self.storage.delete_workflow(skill.workflow_path)
            except Exception:
                # Storage cleanup must not block database deletion.
                pass
        self.session.delete(skill)
        self.session.commit()
        self.audit.record(
            action="skill.delete",
            actor_id=actor_id,
            skill_id=skill_id,
            args={"name": skill.name},
            request_id=request_id,
            ip=ip,
        )

    def import_workflow(
        self,
        data: WorkflowImportRequest,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> Skill:
        skill = self.create_skill(data, actor_id=actor_id, request_id=request_id, ip=ip)
        workflow_path = self.storage.save_workflow(skill.id, data.workflow)
        skill.workflow_path = workflow_path
        self.session.commit()
        self.session.refresh(skill)
        self.audit.record(
            action="skill.import_workflow",
            actor_id=actor_id,
            skill_id=skill.id,
            args={"workflow_path": workflow_path, "workflow_size": len(data.workflow)},
            request_id=request_id,
            ip=ip,
        )
        return skill

    def submit_job(
        self,
        skill_id: str,
        args: dict[str, Any],
        *,
        actor_id: str | None = None,
        server_id: str | None = None,
        timeout: int | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> Job:
        skill = self._get_skill(skill_id)
        if not skill.enabled:
            raise SkillValidationError("Skill is disabled")
        normalized = validate_args(skill.args_schema, args, skill.defaults)

        if idempotency_key:
            existing = self.session.scalar(
                select(Job).where(Job.skill_id == skill_id, Job.idempotency_key == idempotency_key)
            )
            if existing is not None:
                return existing

        job = Job(
            skill_id=skill.id,
            status="queued",
            input_args=args,
            normalized_args=normalized,
            server_id=server_id or skill.server_id,
            timeout_seconds=timeout or skill.timeout,
            actor_id=actor_id,
            max_attempts=3,
            idempotency_key=idempotency_key,
        )
        self.session.add(job)
        self.session.commit()
        self.session.refresh(job)
        self.audit.record(
            action="skill.submit",
            actor_id=actor_id,
            skill_id=skill.id,
            job_id=job.id,
            args=args,
            status="queued",
            request_id=request_id,
            ip=ip,
        )
        self._record_job_event(job, "queued", "queued", "Job queued", actor_id=actor_id)
        return job

    async def invoke_job(
        self,
        skill_id: str,
        args: dict[str, Any],
        *,
        actor_id: str | None = None,
        server_id: str | None = None,
        timeout: int | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> Job:
        job = self.submit_job(
            skill_id,
            args,
            actor_id=actor_id,
            server_id=server_id,
            timeout=timeout,
            idempotency_key=idempotency_key,
            request_id=request_id,
            ip=ip,
        )
        await self.execute_job(job.id)
        self.session.refresh(job)
        return job

    async def execute_job(self, job_id: str, cancel_event: asyncio.Event | None = None) -> Job:
        job = self._get_job(job_id)
        if job.status in {"succeeded", "failed", "canceled", "timeout"}:
            return job

        skill = self.session.get(Skill, job.skill_id)
        if skill is None:
            job.status = "failed"
            job.error = {"code": "skill_not_found", "message": "Skill was deleted"}
            job.finished_at = utcnow()
            self.session.commit()
            self._record_job_event(job, "failed", "failed", "Skill was deleted")
            return job

        if job.cancel_requested:
            job.status = "canceled"
            job.finished_at = utcnow()
            self.session.commit()
            self._record_job_event(job, "canceled", "canceled", "Job canceled before execution")
            return job

        try:
            normalized = validate_args(skill.args_schema, job.input_args, skill.defaults)
        except SkillValidationError as exc:
            job.status = "failed"
            job.error = exc.to_dict()
            job.finished_at = utcnow()
            self.session.commit()
            self.audit.record(
                action="skill.execute",
                skill_id=skill.id,
                job_id=job.id,
                args=job.input_args,
                status="failed",
                error_code=exc.code,
            )
            self._record_job_event(job, "failed", "failed", exc.message, payload=exc.to_dict())
            return job

        job.normalized_args = normalized
        job.status = "running"
        job.attempt += 1
        job.started_at = job.started_at or utcnow()
        job.heartbeat_at = utcnow()
        self.session.commit()
        self._record_job_event(job, "running", "running", "Job started")

        semaphore = await self.concurrency.acquire(skill.id, skill.max_concurrency)
        context = ExecutionContext(
            job_id=job.id,
            skill_id=skill.id,
            cancel_event=cancel_event or asyncio.Event(),
            timeout=job.timeout_seconds,
            server_id=job.server_id,
        )
        try:
            outputs = await asyncio.wait_for(
                self.executor.execute(skill, normalized, context),
                timeout=job.timeout_seconds,
            )
            job.outputs = outputs
            job.status = "succeeded"
            job.error = None
            job.external_job_id = context.external_job_id
            job.finished_at = utcnow()
            self.audit.record(
                action="skill.execute",
                skill_id=skill.id,
                job_id=job.id,
                args=job.input_args,
                status="succeeded",
            )
            self._record_job_event(job, "succeeded", "succeeded", "Job succeeded", payload={"outputs": job.outputs})
        except asyncio.TimeoutError as exc:
            raise SkillTimeoutError("Skill execution timed out") from exc
        except Exception as exc:
            job.finished_at = utcnow()
            job.external_job_id = context.external_job_id
            code = getattr(exc, "code", "skill_execution_failed")
            message = getattr(exc, "message", str(exc))
            details = getattr(exc, "details", None)
            job.error = {"code": code, "message": message, "details": details or {}}
            if code == "skill_canceled":
                job.status = "canceled"
            elif code == "skill_timeout":
                job.status = "timeout"
            else:
                job.status = "failed"
            self.audit.record(
                action="skill.execute",
                skill_id=skill.id,
                job_id=job.id,
                args=job.input_args,
                status=job.status,
                error_code=code,
            )
            self._record_job_event(
                job,
                job.status,
                job.status,
                message=message,
                payload={"code": code, "details": details or {}},
            )
        finally:
            self.concurrency.release(skill.id, semaphore)
            self.session.commit()
        return job

    def list_jobs(
        self,
        *,
        skill_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[Job]:
        statement = select(Job).order_by(Job.created_at.desc()).limit(min(limit, 500))
        if skill_id:
            statement = statement.where(Job.skill_id == skill_id)
        if status:
            statement = statement.where(Job.status == status)
        return list(self.session.scalars(statement).all())

    def cancel_job(
        self,
        job_id: str,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> Job:
        job = self._get_job(job_id)
        if job.status in {"succeeded", "failed", "canceled", "timeout"}:
            return job
        if job.status == "queued":
            job.status = "canceled"
            job.finished_at = utcnow()
        else:
            job.cancel_requested = True
        self.session.commit()
        self.audit.record(
            action="job.cancel",
            actor_id=actor_id,
            skill_id=job.skill_id,
            job_id=job.id,
            args={"status": job.status},
            status="success",
            request_id=request_id,
            ip=ip,
        )
        self._record_job_event(
            job,
            "canceled" if job.status == "canceled" else "cancel_requested",
            job.status,
            "Job canceled" if job.status == "canceled" else "Cancel requested",
            actor_id=actor_id,
        )
        return job

    async def check_dependencies(self, skill_id: str) -> dict[str, Any]:
        skill = self._get_skill(skill_id)
        return await self.dependency_service.check(skill)

    def list_audit_logs(self, *, skill_id: str | None = None, limit: int = 100) -> list[AuditLog]:
        statement = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500))
        if skill_id:
            statement = statement.where(AuditLog.skill_id == skill_id)
        return list(self.session.scalars(statement).all())
