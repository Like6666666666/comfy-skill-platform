"""Local/desktop database bootstrap.

Docker and production deployments should use Alembic migrations plus
``python -m scripts.seed``. This module is used by the Electron desktop build
when ``AUTO_INIT_DB=true`` so a fresh SQLite database is usable without a
manual initialization step.
"""

from __future__ import annotations

import os
import secrets

from sqlalchemy import select

from app.db import Base, create_db_engine, create_session_factory
from app.orchestration.auth_service import AuthService
from app.orchestration.models import Role, User
from app.orchestration.security import hash_password
from app.orchestration import models as orchestration_models  # noqa: F401
from app.skills import models as skill_models  # noqa: F401
from app.tokens import models as token_models  # noqa: F401
from app.settings import models as settings_models  # noqa: F401
from app.local_skills import models as local_skill_models  # noqa: F401

ROLE_PERMISSIONS = {
    "admin": ["*"],
    "operator": ["skills:write", "jobs:write", "workflows:write", "audit:read"],
    "viewer": ["read"],
}


def initialize_database(
    *,
    database_url: str | None = None,
    seed_admin: bool = True,
) -> None:
    """Create tables and idempotently seed roles/admin for local SQLite."""

    url = database_url or os.getenv("DATABASE_URL", "sqlite:///./data/skills.db")
    engine = create_db_engine(url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    session = session_factory()

    try:
        for role_name, permissions in ROLE_PERMISSIONS.items():
            role = session.scalar(select(Role).where(Role.name == role_name))
            if role is None:
                session.add(Role(name=role_name, permissions=permissions))
            else:
                role.permissions = permissions
        session.commit()

        if not seed_admin:
            return

        username = os.getenv("SEED_ADMIN_USERNAME", "admin")
        password = os.getenv("SEED_ADMIN_PASSWORD")
        admin_role = session.scalar(select(Role).where(Role.name == "admin"))
        if admin_role is None:
            raise RuntimeError("admin role was not created")

        existing = session.scalar(select(User).where(User.username == username))
        if existing is not None:
            existing.role_id = admin_role.id
            existing.is_active = True
            if password:
                existing.password_hash = hash_password(password)
            session.commit()
            return

        generated_password = False
        if not password:
            password = secrets.token_urlsafe(24)
            generated_password = True

        AuthService(session).create_user(
            username=username,
            password=password,
            role_name="admin",
        )
        if generated_password:
            print(f"One-time generated admin password: {password}")
    finally:
        session.close()
        engine.dispose()
