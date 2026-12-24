"""Token gateway call audit service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.tokens.models import ApiToken, TokenUsageLog
from app.tokens.security import redact_secret_text


class TokenAuditService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        *,
        token: ApiToken | None,
        model: str,
        endpoint: str,
        status: str,
        http_status: int | None = None,
        latency_ms: int | None = None,
        usage: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> TokenUsageLog:
        usage = usage or {}
        error = error or {}
        entry = TokenUsageLog(
            token_id=token.id if token else None,
            token_prefix=token.token_prefix if token else None,
            subject_type=token.subject_type if token else None,
            subject_id=token.subject_id if token else None,
            purpose=token.purpose if token else None,
            model=model[:200],
            endpoint=endpoint[:300],
            status=status,
            http_status=http_status,
            latency_ms=latency_ms,
            prompt_tokens=_as_int(usage.get("prompt_tokens")),
            completion_tokens=_as_int(usage.get("completion_tokens")),
            total_tokens=_as_int(usage.get("total_tokens")),
            error_code=str(error.get("code"))[:100] if error.get("code") else None,
            error_message=redact_secret_text(str(error.get("message", "")))[:1000] or None,
            request_id=request_id,
        )
        self.session.add(entry)
        self.session.commit()
        return entry

    def list_logs(self, token_id: str | None = None, limit: int = 100) -> list[TokenUsageLog]:
        query = self.session.query(TokenUsageLog)
        if token_id:
            query = query.filter(TokenUsageLog.token_id == token_id)
        return query.order_by(TokenUsageLog.created_at.desc()).limit(limit).all()


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
