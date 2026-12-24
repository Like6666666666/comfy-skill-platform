"""Unified audit query service."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.skills.models import AuditLog
from app.tokens.models import TokenUsageLog


class UnifiedAuditService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_skill_audit(
        self,
        *,
        actor_id: str | None = None,
        action: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[AuditLog]:
        statement = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500))
        if actor_id:
            statement = statement.where(AuditLog.actor_id == actor_id)
        if action:
            statement = statement.where(AuditLog.action == action)
        if status:
            statement = statement.where(AuditLog.status == status)
        return list(self.session.scalars(statement).all())

    def list_llm_audit(
        self,
        *,
        token_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[TokenUsageLog]:
        statement = select(TokenUsageLog).order_by(TokenUsageLog.created_at.desc()).limit(min(limit, 500))
        if token_id:
            statement = statement.where(TokenUsageLog.token_id == token_id)
        if status:
            statement = statement.where(TokenUsageLog.status == status)
        return list(self.session.scalars(statement).all())
