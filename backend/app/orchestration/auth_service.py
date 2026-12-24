"""User, role and platform API key service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.orchestration.errors import ConflictError, NotFoundError, ValidationError
from app.orchestration.models import ApiKey, Role, User
from app.orchestration.security import (
    api_key_prefix,
    generate_platform_api_key,
    hash_api_key,
    hash_password,
    verify_password,
)


class AuthService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def authenticate(self, username: str, password: str) -> User:
        user = self.session.scalar(select(User).where(User.username == username))
        if user is None or not verify_password(password, user.password_hash):
            raise ValidationError("Invalid username or password")
        if not user.is_active:
            raise ValidationError("User is inactive")
        user.last_login_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.refresh(user)
        return user

    def get_role(self, role_name: str) -> Role:
        role = self.session.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            raise NotFoundError(f"Role not found: {role_name}")
        return role

    def create_user(
        self,
        *,
        username: str,
        password: str,
        role_name: str = "viewer",
        actor_id: str | None = None,
    ) -> User:
        if len(password) < 8:
            raise ValidationError("Password must be at least 8 characters")
        role = self.get_role(role_name)
        user = User(
            username=username,
            password_hash=hash_password(password),
            role_id=role.id,
        )
        self.session.add(user)
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise ConflictError("Username already exists") from exc
        self.session.refresh(user)
        return user

    def list_users(self) -> list[User]:
        return list(self.session.scalars(select(User).order_by(User.created_at.desc())).all())

    def create_api_key(
        self,
        *,
        user_id: str,
        name: str,
        scopes: list[str] | None = None,
        expires_at: datetime | None = None,
    ) -> tuple[ApiKey, str]:
        user = self.session.get(User, user_id)
        if user is None:
            raise NotFoundError(f"User not found: {user_id}")
        plaintext = generate_platform_api_key()
        api_key = ApiKey(
            user_id=user.id,
            key_hash=hash_api_key(plaintext),
            key_prefix=api_key_prefix(plaintext),
            name=name,
            scopes=scopes or [],
            expires_at=expires_at,
        )
        self.session.add(api_key)
        self.session.commit()
        self.session.refresh(api_key)
        return api_key, plaintext

    def list_api_keys(self) -> list[ApiKey]:
        return list(self.session.scalars(select(ApiKey).order_by(ApiKey.created_at.desc())).all())

    def revoke_api_key(self, key_id: str) -> ApiKey:
        api_key = self.session.get(ApiKey, key_id)
        if api_key is None:
            raise NotFoundError(f"API key not found: {key_id}")
        api_key.revoked_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.refresh(api_key)
        return api_key
