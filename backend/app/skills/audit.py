"""Audit log service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import AuditLog
from .validation import sanitize_args_for_audit


class AuditService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        *,
        action: str,
        actor_id: str | None = None,
        actor_type: str = "user",
        skill_id: str | None = None,
        job_id: str | None = None,
        args: dict[str, Any] | None = None,
        status: str = "success",
        error_code: str | None = None,
        request_id: str | None = None,
        ip: str | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_type=actor_type,
            actor_id=actor_id,
            skill_id=skill_id,
            job_id=job_id,
            action=action,
            args_summary=sanitize_args_for_audit(args or {}),
            status=status,
            error_code=error_code,
            request_id=request_id,
            ip=ip,
        )
        self.session.add(entry)
        self.session.commit()
        return entry
