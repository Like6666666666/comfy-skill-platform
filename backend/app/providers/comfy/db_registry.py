"""SQLAlchemy-backed ComfyUI server registry."""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.orchestration.models import Server
from app.providers.comfy.config import ServerConfig
from app.providers.comfy.errors import ConfigurationError
from app.tokens.credentials import EnvGatewayCredentialProvider, GatewayCredentialProvider


class SqlAlchemyServerRegistry:
    """Resolve enabled ``servers`` rows into transient ComfyUI client configs.

    The database stores only ``credential_ref`` (an environment variable name
    or future secret reference). The resolved token is kept in memory and is
    never written to ServerConfig repr/log output.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session],
        credential_provider: GatewayCredentialProvider | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.credential_provider = credential_provider or EnvGatewayCredentialProvider(
            "COMFY_API_TOKEN"
        )

    async def get(self, server_id: str) -> ServerConfig:
        with self.session_factory() as session:
            server = session.get(Server, server_id)
            if server is None:
                raise ConfigurationError(f"Unknown ComfyUI server_id: {server_id}")
            if not server.enabled:
                raise ConfigurationError(f"ComfyUI server is disabled: {server_id}")

            token: str | None = None
            if server.credential_ref:
                token = await self.credential_provider.resolve(server.credential_ref)

            return ServerConfig(
                server_id=server.id,
                base_url=server.base_url,
                name=server.name,
                token=token,
                credential_ref=server.credential_ref,
                enabled=server.enabled,
                allow_anonymous=not bool(token),
                metadata=dict(server.metadata_json or {}),
            )

    async def list(self) -> list[ServerConfig]:
        with self.session_factory() as session:
            rows = list(
                session.scalars(select(Server).order_by(Server.created_at.desc())).all()
            )
            configs: list[ServerConfig] = []
            for server in rows:
                token: str | None = None
                if server.credential_ref:
                    # Listing is intentionally best-effort: one missing secret
                    # should not hide all other configured servers.
                    try:
                        token = await self.credential_provider.resolve(server.credential_ref)
                    except Exception:
                        token = None
                configs.append(
                    ServerConfig(
                        server_id=server.id,
                        base_url=server.base_url,
                        name=server.name,
                        token=token,
                        credential_ref=server.credential_ref,
                        enabled=server.enabled,
                        allow_anonymous=not bool(token),
                        metadata=dict(server.metadata_json or {}),
                    )
                )
            return configs
