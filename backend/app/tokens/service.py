"""Internal token issuance, authentication, quota and audited LLM calls."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.skills.models import utcnow
from app.tokens.audit import TokenAuditService
from app.tokens.errors import (
    InternalTokenError,
    InternalTokenExpiredError,
    InternalTokenRevokedError,
    TokenNotFoundError,
    TokenQuotaExceededError,
)
from app.tokens.models import ApiToken, TokenUsageLog
from app.tokens.schemas import ChatCompletionRequest, TokenCreate, TokenIssueResult, TokenRead
from app.tokens.security import generate_internal_token, hash_token


class TokenService:
    def __init__(
        self,
        session: Session,
        gateway: Any,
        audit_service: TokenAuditService | None = None,
    ) -> None:
        self.session = session
        self.gateway = gateway
        self.audit = audit_service or TokenAuditService(session)

    def issue_token(self, payload: TokenCreate, *, actor_id: str | None = None) -> TokenIssueResult:
        plaintext = generate_internal_token()
        token = ApiToken(
            name=payload.name,
            token_hash=hash_token(plaintext),
            token_prefix=plaintext[:18],
            subject_type=payload.subject_type,
            subject_id=payload.subject_id,
            purpose=payload.purpose,
            gateway_credential_ref=payload.gateway_credential_ref,
            quota_limit=payload.quota_limit,
            expires_at=payload.expires_at,
            created_by=actor_id,
        )
        self.session.add(token)
        self.session.commit()
        self.session.refresh(token)
        read = TokenRead.model_validate(token)
        return TokenIssueResult(**read.model_dump(), token=plaintext)

    def list_tokens(self, *, limit: int = 100) -> list[ApiToken]:
        return (
            self.session.query(ApiToken)
            .order_by(ApiToken.created_at.desc())
            .limit(min(limit, 500))
            .all()
        )

    def get_token(self, token_id: str) -> ApiToken:
        token = self.session.get(ApiToken, token_id)
        if token is None:
            raise TokenNotFoundError(f"Token not found: {token_id}")
        return token

    def revoke_token(self, token_id: str, *, actor_id: str | None = None) -> ApiToken:
        token = self.get_token(token_id)
        token.revoked_at = utcnow()
        self.session.commit()
        self.session.refresh(token)
        return token

    def authenticate(self, authorization: str | None) -> ApiToken:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise InternalTokenError("Missing or invalid Authorization header")
        plaintext = authorization[7:].strip()
        if not plaintext:
            raise InternalTokenError("Missing bearer token")

        token = (
            self.session.query(ApiToken)
            .filter(ApiToken.token_hash == hash_token(plaintext))
            .first()
        )
        if token is None:
            raise InternalTokenError("Invalid internal token")
        if token.revoked_at is not None:
            raise InternalTokenRevokedError("Internal token has been revoked")
        if token.expires_at is not None:
            expires_at = token.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= utcnow():
                raise InternalTokenExpiredError("Internal token has expired")

        token.last_used_at = utcnow()
        self.session.commit()
        return token

    def list_usage(self, token_id: str | None = None, limit: int = 100) -> list[TokenUsageLog]:
        return self.audit.list_logs(token_id=token_id, limit=limit)

    async def chat_completion(
        self,
        token: ApiToken | TokenRead | None,
        payload: ChatCompletionRequest | dict[str, Any],
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if token is not None and not isinstance(token, ApiToken):
            token = self.get_token(token.id)
        if token is not None:
            self._check_quota(token)
        model = payload.model if isinstance(payload, ChatCompletionRequest) else payload.get("model", "unknown")
        gateway_payload = (
            payload.to_gateway_payload()
            if isinstance(payload, ChatCompletionRequest)
            else dict(payload)
        )
        credential_ref = token.gateway_credential_ref if token is not None else None
        started = time.perf_counter()

        try:
            response = await self.gateway.chat_completion(
                gateway_payload,
                credential_ref=credential_ref,
                request_id=request_id,
            )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            self.audit.record(
                token=token,
                model=str(model),
                endpoint="/v1/chat/completions",
                status="failed",
                latency_ms=latency_ms,
                error=self._error_dict(exc),
                request_id=request_id,
            )
            raise

        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = response.get("usage") if isinstance(response, dict) else None
        self.audit.record(
            token=token,
            model=str(model),
            endpoint="/v1/chat/completions",
            status="success",
            latency_ms=latency_ms,
            usage=usage,
            request_id=request_id,
        )

        if token is not None:
            if isinstance(usage, dict):
                total_tokens = _as_int(usage.get("total_tokens")) or 0
                token.used_tokens += total_tokens
                token.used_quota += total_tokens
            token.last_used_at = utcnow()
            self.session.commit()
        return response

    async def list_models(self, token: ApiToken | None) -> dict[str, Any]:
        credential_ref = token.gateway_credential_ref if token is not None else None
        return await self.gateway.list_models(credential_ref=credential_ref)

    async def gateway_health(self) -> dict[str, Any]:
        return await self.gateway.health_check()

    def _check_quota(self, token: ApiToken) -> None:
        if token.quota_limit is not None and token.used_quota >= token.quota_limit:
            raise TokenQuotaExceededError(
                "Internal token quota exceeded",
                details={"quota_limit": token.quota_limit, "used_quota": token.used_quota},
            )

    @staticmethod
    def _error_dict(exc: Exception) -> dict[str, Any]:
        return {
            "code": getattr(exc, "code", "token_gateway_error"),
            "message": str(exc),
        }


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
