"""Unified audit routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.orchestration.deps import get_audit_service
from app.orchestration.audit import UnifiedAuditService
from app.orchestration.schemas import AuditRead
from app.tokens.schemas import TokenUsageRead

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("", response_model=list[AuditRead])
async def list_audit(
    actor_id: str | None = None,
    action: str | None = None,
    status: str | None = None,
    limit: int = 100,
    service: UnifiedAuditService = Depends(get_audit_service),
):
    return service.list_skill_audit(
        actor_id=actor_id, action=action, status=status, limit=limit
    )


@router.get("/llm", response_model=list[TokenUsageRead])
async def list_llm_audit(
    token_id: str | None = None,
    status: str | None = None,
    limit: int = 100,
    service: UnifiedAuditService = Depends(get_audit_service),
):
    return service.list_llm_audit(token_id=token_id, status=status, limit=limit)
