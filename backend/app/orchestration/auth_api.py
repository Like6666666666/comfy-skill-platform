"""Authentication and admin user/API-key routes."""

from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.orchestration.auth import Principal, get_current_principal, require_roles
from app.orchestration.auth_service import AuthService
from app.orchestration.deps import get_auth_service
from app.orchestration.schemas import (
    ApiKeyCreated,
    ApiKeyCreate,
    ApiKeyRead,
    LoginRequest,
    TokenResponse,
    UserCreate,
    UserRead,
)
from app.orchestration.security import create_access_token
from app.deps import get_db

public_router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
admin_router = APIRouter(prefix="/api/v1", tags=["auth-admin"])


@public_router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
):
    user = service.authenticate(payload.username, payload.password)
    expires_minutes = int(os.getenv("PLATFORM_JWT_EXPIRE_MINUTES", "60"))
    access_token = create_access_token(
        user_id=user.id,
        role=user.role.name,
        expires_minutes=expires_minutes,
    )
    user_read = UserRead.model_validate(user)
    user_read.role_name = user.role.name
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_minutes * 60,
        user=user_read,
    )


@admin_router.get("/auth/me", response_model=UserRead)
async def me(
    principal: Principal = Depends(get_current_principal),
    session: Session = Depends(get_db),
):
    from app.orchestration.models import User

    user = session.get(User, principal.user_id)
    user_read = UserRead.model_validate(user)
    user_read.role_name = user.role.name
    return user_read


@admin_router.post("/users", response_model=UserRead, status_code=201)
async def create_user(
    payload: UserCreate,
    service: AuthService = Depends(get_auth_service),
    principal: Principal = Depends(require_roles("admin")),
):
    return service.create_user(
        username=payload.username,
        password=payload.password,
        role_name=payload.role,
        actor_id=principal.user_id,
    )


@admin_router.get("/users", response_model=list[UserRead])
async def list_users(
    service: AuthService = Depends(get_auth_service),
    principal: Principal = Depends(require_roles("admin")),
):
    return service.list_users()


@admin_router.post("/auth/api-keys", response_model=ApiKeyCreated, status_code=201)
async def create_api_key(
    payload: ApiKeyCreate,
    service: AuthService = Depends(get_auth_service),
    principal: Principal = Depends(require_roles("admin")),
):
    api_key, plaintext = service.create_api_key(
        user_id=payload.user_id,
        name=payload.name,
        scopes=payload.scopes,
        expires_at=payload.expires_at,
    )
    safe = ApiKeyRead.model_validate(api_key)
    return ApiKeyCreated(**safe.model_dump(), api_key=plaintext)


@admin_router.get("/auth/api-keys", response_model=list[ApiKeyRead])
async def list_api_keys(
    service: AuthService = Depends(get_auth_service),
    principal: Principal = Depends(require_roles("admin")),
):
    return service.list_api_keys()


@admin_router.delete("/auth/api-keys/{key_id}", response_model=ApiKeyRead)
async def revoke_api_key(
    key_id: str,
    service: AuthService = Depends(get_auth_service),
    principal: Principal = Depends(require_roles("admin")),
):
    return service.revoke_api_key(key_id)
