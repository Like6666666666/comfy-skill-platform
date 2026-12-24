"""Job event persistence and polling helpers."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.orchestration.models import JobEvent


class JobEventService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        job_id: str,
        event_type: str,
        status: str,
        *,
        message: str | None = None,
        payload: dict[str, Any] | None = None,
        actor_id: str | None = None,
        commit: bool = True,
    ) -> JobEvent:
        event = JobEvent(
            job_id=job_id,
            event_type=event_type,
            status=status,
            message=message,
            payload=payload or {},
            actor_id=actor_id,
        )
        self.session.add(event)
        if commit:
            self.session.commit()
            self.session.refresh(event)
        return event

    def list_events(
        self,
        job_id: str,
        *,
        after_id: str | None = None,
        limit: int = 200,
    ) -> list[JobEvent]:
        statement = (
            select(JobEvent)
            .where(JobEvent.job_id == job_id)
            .order_by(JobEvent.created_at.asc(), JobEvent.id.asc())
            .limit(min(limit, 1000))
        )
        events = list(self.session.scalars(statement).all())
        if after_id:
            seen = False
            filtered: list[JobEvent] = []
            for event in events:
                if seen:
                    filtered.append(event)
                elif event.id == after_id:
                    seen = True
            return filtered
        return events
