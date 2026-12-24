"""Authentication and RBAC dependencies."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.deps import get_db
from app.orchestration.errors import AuthenticationError, AuthorizationError
from app.orchestration.models import ApiKey, User
from app.orchestration.security import decode_access_token, hash_api_key


@dataclass
class Principal:
    user_id: str
    username: str
    role: str
    api_key_id: str | None = None
    scopes: list[str] = field(default_factory=list)


def _bearer_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise AuthenticationError("Missing bearer token")
    token = header[7:].strip()
    if not token:
        raise AuthenticationError("Empty bearer token")
    return token


async def _authenticate_api_key(token: str, session: Session) -> Principal:
    api_key = (
        session.query(ApiKey)
        .filter(ApiKey.key_hash == hash_api_key(token))
        .first()
    )
    if api_key is None:
        raise AuthenticationError("Invalid API key")
    if api_key.revoked_at is not None:
        raise AuthenticationError("API key has been revoked")
    if api_key.expires_at is not None:
        expires_at = api_key.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise AuthenticationError("API key has expired")
    user = session.get(User, api_key.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("API key owner is inactive")
    api_key.last_used_at = datetime.now(timezone.utc)
    session.commit()
    return Principal(
        user_id=user.id,
        username=user.username,
        role=user.role.name,
        api_key_id=api_key.id,
        scopes=list(api_key.scopes or []),
    )


async def _authenticate_jwt(token: str, session: Session) -> Principal:
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        raise AuthenticationError("Invalid or expired access token") from exc
    user = session.get(User, payload.get("sub", ""))
    if user is None or not user.is_active:
        raise AuthenticationError("User is inactive")
    return Principal(
        user_id=user.id,
        username=user.username,
        role=user.role.name,
        scopes=["jwt"],
    )


async def _authenticate_internal_token(token: str, session: Session) -> Principal:
    # Local import avoids a module-level cycle between orchestration auth and
    # the token service. Authentication only needs the session; the gateway is
    # not used while resolving the internal token.
    from app.tokens.service import TokenService

    internal_token = TokenService(session, None).authenticate(f"Bearer {token}")
    return Principal(
        user_id=internal_token.id,
        username=f"internal:{internal_token.token_prefix}",
        role="operator",
        scopes=["llm-token"],
    )


async def get_current_principal(
    request: Request,
    session: Session = Depends(get_db),
) -> Principal:
    token = _bearer_token(request)
    if token.startswith("sk-platform-"):
        principal = await _authenticate_api_key(token, session)
    else:
        try:
            principal = await _authenticate_jwt(token, session)
        except AuthenticationError:
            # The OpenAI-compatible LLM proxy also accepts platform-issued
            # internal tokens. Other routes continue to reject invalid JWTs.
            if request.url.path.startswith("/api/v1/llm/"):
                principal = await _authenticate_internal_token(token, session)
            else:
                raise
    request.state.principal = principal
    return principal


def _is_admin_only(path: str) -> bool:
    return path.startswith(("/api/v1/users", "/api/v1/auth/api-keys", "/api/v1/servers", "/api/v1/tokens"))


def _is_operator_write(path: str, method: str) -> bool:
    if method == "GET":
        return False
    return path.startswith(
        (
            "/api/v1/skills",
            "/api/v1/workflows",
            "/api/v1/jobs",
            "/api/v1/llm",
            "/api/v1/audit",
        )
    )


async def enforce_rbac(
    request: Request,
    principal: Principal = Depends(get_current_principal),
) -> Principal:
    path = request.url.path
    method = request.method
    if path.startswith("/api/v1/auth/me"):
        return principal

    if _is_admin_only(path):
        if principal.role != "admin":
            raise AuthorizationError("Admin role required")
        return principal

    if method == "GET":
        return principal

    if _is_operator_write(path, method):
        if principal.role not in {"admin", "operator"}:
            raise AuthorizationError("Operator or admin role required")
        return principal

    # Unknown write paths default to authenticated users; explicit routers can
    # add stricter role dependencies when needed.
    return principal


def require_roles(*roles: str):
    async def dependency(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in roles:
            raise AuthorizationError(f"One of roles {', '.join(roles)} is required")
        return principal

    return dependency
