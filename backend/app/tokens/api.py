"""REST API for internal tokens and OpenAI-compatible LLM proxy."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query

from app.tokens.deps import get_token_service
from app.tokens.errors import InternalTokenError
from app.tokens.schemas import (
    ChatCompletionRequest,
    GatewayHealthResponse,
    TokenCreate,
    TokenIssueResult,
    TokenRead,
    TokenUsageRead,
)
from app.tokens.service import TokenService

router = APIRouter(prefix="/api/v1", tags=["tokens"])


def _resolve_llm_token(authorization: str | None, service: TokenService):
    """Resolve an internal token, or allow a platform JWT/API key caller.

    Platform callers are already authenticated by the global RBAC dependency;
    they do not have an internal token quota. Internal tokens retain quota and
    usage auditing.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise InternalTokenError("Missing or invalid Authorization header")
    raw_token = authorization[7:].strip()
    if raw_token.startswith("sk-platform-") or raw_token.count(".") == 2:
        return None
    return service.authenticate(authorization)


@router.post("/tokens", response_model=TokenIssueResult, status_code=201)
async def issue_token(
    payload: TokenCreate,
    service: TokenService = Depends(get_token_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
):
    return service.issue_token(payload, actor_id=actor_id)


@router.get("/tokens", response_model=list[TokenRead])
async def list_tokens(
    limit: int = Query(default=100, ge=1, le=500),
    service: TokenService = Depends(get_token_service),
):
    return service.list_tokens(limit=limit)


@router.get("/tokens/{token_id}", response_model=TokenRead)
async def get_token(token_id: str, service: TokenService = Depends(get_token_service)):
    return service.get_token(token_id)


@router.post("/tokens/{token_id}/revoke", response_model=TokenRead)
async def revoke_token(
    token_id: str,
    service: TokenService = Depends(get_token_service),
    actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
):
    return service.revoke_token(token_id, actor_id=actor_id)


@router.get("/tokens/{token_id}/usage", response_model=list[TokenUsageRead])
async def list_token_usage(
    token_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    service: TokenService = Depends(get_token_service),
):
    return service.list_usage(token_id=token_id, limit=limit)


@router.get("/usage-logs", response_model=list[TokenUsageRead])
async def list_usage_logs(
    token_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    service: TokenService = Depends(get_token_service),
):
    return service.list_usage(token_id=token_id, limit=limit)


@router.post("/llm/chat/completions")
async def chat_completions(
    payload: ChatCompletionRequest,
    authorization: str | None = Header(default=None),
    service: TokenService = Depends(get_token_service),
    request_id: str | None = Header(default=None, alias="X-Request-Id"),
):
    token = _resolve_llm_token(authorization, service)
    return await service.chat_completion(token, payload, request_id=request_id)


@router.get("/llm/models")
async def list_models(
    authorization: str | None = Header(default=None),
    service: TokenService = Depends(get_token_service),
):
    token = _resolve_llm_token(authorization, service)
    return await service.list_models(token)


@router.get("/gateway/health", response_model=GatewayHealthResponse)
async def gateway_health(service: TokenService = Depends(get_token_service)):
    return await service.gateway_health()
