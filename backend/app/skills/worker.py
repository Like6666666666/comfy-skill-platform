"""Database-backed Skill job worker.

The worker claims queued jobs with a conditional UPDATE, executes them through
SkillService, sends heartbeats, observes cancellation and requeues retryable jobs.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import timedelta
from typing import Any, Callable

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from .executor import RetryPolicy
from .models import Job
from .service import SkillService, utcnow

logger = logging.getLogger("app.skills.worker")


class SkillWorker:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        service_factory: Callable[[Session], SkillService],
        *,
        poll_interval: float = 1.0,
        worker_id: str | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.service_factory = service_factory
        self.poll_interval = poll_interval
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self.retry_policy = retry_policy or RetryPolicy()
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._stopping = asyncio.Event()

    async def run_once(self) -> int:
        session = self.session_factory()
        tasks: list[asyncio.Task] = []
        try:
            now = utcnow()
            jobs = list(
                session.scalars(
                    select(Job)
                    .where(Job.status == "queued")
                    .where(or_(Job.available_at.is_(None), Job.available_at <= now))
                    .order_by(Job.priority.desc(), Job.created_at.asc())
                    .limit(5)
                ).all()
            )
            for job in jobs:
                result = session.execute(
                    update(Job)
                    .where(Job.id == job.id, Job.status == "queued")
                    .values(
                        status="running",
                        lease_owner=self.worker_id,
                        lease_expires_at=now + timedelta(seconds=30),
                        heartbeat_at=now,
                        started_at=now,
                    )
                )
                session.commit()
                if result.rowcount:
                    tasks.append(asyncio.create_task(self.process_job(job.id)))
        finally:
            session.close()

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        return len(tasks)

    async def process_job(self, job_id: str) -> None:
        session = self.session_factory()
        service = self.service_factory(session)
        cancel_event = asyncio.Event()
        self._cancel_events[job_id] = cancel_event
        heartbeat_task = asyncio.create_task(self._heartbeat(job_id, cancel_event))
        try:
            job = await service.execute_job(job_id, cancel_event)
            if job.status in {"failed", "timeout"}:
                code = (job.error or {}).get("code")
                if self.retry_policy.should_retry(code, job.attempt):
                    delay = self.retry_policy.delay(job.retry_count)
                    job.status = "queued"
                    job.available_at = utcnow() + timedelta(seconds=delay)
                    job.lease_owner = None
                    job.lease_expires_at = None
                    job.retry_count += 1
                    session.commit()
                    logger.info("Requeued job %s after retryable failure", job_id)
        except Exception:
            logger.exception("Worker processing failed for job %s", job_id)
        finally:
            heartbeat_task.cancel()
            self._cancel_events.pop(job_id, None)
            session.close()

    async def _heartbeat(self, job_id: str, cancel_event: asyncio.Event) -> None:
        while True:
            await asyncio.sleep(5)
            session = self.session_factory()
            try:
                job = session.get(Job, job_id)
                if job is None:
                    return
                if job.cancel_requested:
                    cancel_event.set()
                job.heartbeat_at = utcnow()
                session.commit()
            finally:
                session.close()

    async def run_forever(self) -> None:
        logger.info("Skill worker %s started", self.worker_id)
        while not self._stopping.is_set():
            try:
                await self.run_once()
            except Exception:
                logger.exception("Worker poll failed")
            await asyncio.sleep(self.poll_interval)

    def stop(self) -> None:
        self._stopping.set()
