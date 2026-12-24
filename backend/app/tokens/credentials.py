"""Gateway credential resolution.

The database stores only a reference such as an environment variable name.
The real New API token is resolved at request time from the environment or a
future KMS/secret manager; it is never persisted by this backend.
"""

from __future__ import annotations

import os
from typing import Protocol

from app.tokens.errors import GatewayConfigurationError


class GatewayCredentialProvider(Protocol):
    async def resolve(self, ref: str | None = None) -> str:
        ...


class EnvGatewayCredentialProvider:
    def __init__(self, default_env: str = "TOKEN_GATEWAY_API_KEY") -> None:
        self.default_env = default_env

    async def resolve(self, ref: str | None = None) -> str:
        env_name = ref or self.default_env
        if env_name.startswith("env:"):
            env_name = env_name[4:]
        value = os.getenv(env_name)
        if not value:
            raise GatewayConfigurationError(
                f"Gateway credential environment variable is not set: {env_name}"
            )
        return value


class StaticGatewayCredentialProvider:
    """Test/local provider. Credentials are injected in memory only."""

    def __init__(self, credentials: dict[str, str] | None = None, default: str | None = None) -> None:
        self._credentials = credentials or {}
        self._default = default

    async def resolve(self, ref: str | None = None) -> str:
        if ref and ref in self._credentials:
            return self._credentials[ref]
        if self._default:
            return self._default
        raise GatewayConfigurationError("No static gateway credential configured")
