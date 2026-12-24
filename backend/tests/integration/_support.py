from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.deps import get_db
from app.main import app
from app.orchestration.auth_service import AuthService
from app.orchestration.models import Role
from app.skills.deps import get_executor, get_storage
from app.skills.executor import MockSkillExecutor
from app.skills.storage import WorkflowStorage


class IntegrationContext:
    def __init__(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.storage = WorkflowStorage(self.root / "workflows")
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)
        self.session = self.factory()

        for role_name, permissions in [
            ("admin", ["*"]),
            ("operator", ["skills:write", "jobs:write", "workflows:write"]),
            ("viewer", ["read"]),
        ]:
            self.session.add(Role(name=role_name, permissions=permissions))
        self.session.commit()

        auth = AuthService(self.session)
        self.admin = auth.create_user(username="admin", password="AdminPass123!", role_name="admin")
        self.operator = auth.create_user(username="operator", password="OperatorPass123!", role_name="operator")
        self.viewer = auth.create_user(username="viewer", password="ViewerPass123!", role_name="viewer")

        app.state.session_factory = self.factory
        app.dependency_overrides.clear()
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[get_storage] = lambda: self.storage
        app.dependency_overrides[get_executor] = lambda: MockSkillExecutor()
        self.client = TestClient(app)

    def login(self, username: str, password: str) -> str:
        response = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
        assert response.status_code == 200, response.text
        return response.json()["access_token"]

    def auth_headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def close(self) -> None:
        app.dependency_overrides.clear()
        self.session.close()
        self.engine.dispose()
        self.temporary.cleanup()


def sample_skill_payload() -> dict:
    return {
        "name": "integration-txt2img",
        "description": "Integration test skill",
        "args_schema": {
            "type": "object",
            "required": ["prompt"],
            "properties": {
                "prompt": {"type": "string", "minLength": 1, "maxLength": 200},
            },
        },
        "defaults": {},
        "runtime_type": "mock",
        "timeout": 10,
        "max_concurrency": 2,
        "enabled": True,
    }
