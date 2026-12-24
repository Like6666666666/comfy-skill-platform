"""FastAPI dependencies for the token gateway layer."""

from __future__ import annotations

import os

from fastapi import Depends
from sqlalchemy.orm import Session

from app.deps import get_db
from app.tokens.audit import TokenAuditService
from app.tokens.client import TokenGatewayClient
from app.tokens.config import TokenGatewayConfig
from app.tokens.credentials import EnvGatewayCredentialProvider
from app.tokens.mock import MockTokenGateway
from app.tokens.service import TokenService

_gateway_client = None


def get_token_gateway():
    global _gateway_client
    if _gateway_client is None:
        base_url = os.getenv("TOKEN_GATEWAY_BASE_URL", "")
        use_mock = os.getenv("TOKEN_GATEWAY_MOCK", "true").strip().lower() == "true"
        if use_mock or base_url.startswith("mock://"):
            _gateway_client = MockTokenGateway()
        else:
            config = TokenGatewayConfig.from_env()
            _gateway_client = TokenGatewayClient(
                config,
                EnvGatewayCredentialProvider(config.api_key_env),
            )
    return _gateway_client


def get_token_audit_service(session: Session = Depends(get_db)) -> TokenAuditService:
    return TokenAuditService(session)


def get_token_service(
    session: Session = Depends(get_db),
    gateway=Depends(get_token_gateway),
    audit_service: TokenAuditService = Depends(get_token_audit_service),
) -> TokenService:
    return TokenService(session, gateway, audit_service)
