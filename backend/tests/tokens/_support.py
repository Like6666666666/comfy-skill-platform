from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.tokens.audit import TokenAuditService
from app.tokens.models import ApiToken, TokenUsageLog  # noqa: F401
from app.tokens.mock import MockTokenGateway
from app.tokens.schemas import TokenCreate
from app.tokens.service import TokenService


def make_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def make_service(*, gateway=None):
    factory = make_session_factory()
    session = factory()
    gateway = gateway or MockTokenGateway()
    audit = TokenAuditService(session)
    service = TokenService(session, gateway, audit)
    return service, factory, session, gateway


def sample_token_payload(**overrides) -> TokenCreate:
    payload = {
        "name": "agent-test-token",
        "subject_type": "agent",
        "subject_id": "agent-1",
        "purpose": "unit test LLM calls",
        "gateway_credential_ref": "TOKEN_GATEWAY_API_KEY",
        "quota_limit": 1000,
    }
    payload.update(overrides)
    return TokenCreate(**payload)
