"""Server-id routing for multiple ComfyUI/proxy instances.

The future SQLAlchemy ``servers`` table can implement ``ServerRegistry``; the
router only depends on the small protocol below and therefore remains testable.
"""

from __future__ import annotations

from typing import Any, Callable, Protocol

from .client import ComfyClient
from .config import ServerConfig
from .errors import ConfigurationError
from .mock import MockComfyClient


class ServerRegistry(Protocol):
    async def get(self, server_id: str) -> ServerConfig: ...

    async def list(self) -> list[ServerConfig]: ...


class SecretResolver(Protocol):
    async def resolve(self, credential_ref: str) -> str: ...


class InMemoryServerRegistry:
    """In-memory registry used by tests and local development."""

    def __init__(
        self,
        servers: list[ServerConfig] | None = None,
        *,
        default_server_id: str | None = None,
    ) -> None:
        self._servers: dict[str, ServerConfig] = {}
        self.default_server_id = default_server_id
        for server in servers or []:
            self.register(server)

    def register(self, server: ServerConfig) -> None:
        self._servers[server.server_id] = server
        if self.default_server_id is None:
            self.default_server_id = server.server_id

    async def get(self, server_id: str) -> ServerConfig:
        server = self._servers.get(server_id)
        if server is None:
            raise ConfigurationError(f"Unknown ComfyUI server_id: {server_id}")
        return server

    async def list(self) -> list[ServerConfig]:
        return list(self._servers.values())


class ComfyClientRouter:
    """Route calls to a cached ComfyClient by ``server_id``."""

    def __init__(
        self,
        registry: ServerRegistry,
        *,
        secret_resolver: SecretResolver | None = None,
        default_client: Any | None = None,
        client_factory: Callable[[ServerConfig, str | None], Any] | None = None,
    ) -> None:
        self.registry = registry
        self.secret_resolver = secret_resolver
        self.default_client = default_client
        self.client_factory = client_factory or self._default_client_factory
        self._clients: dict[str, Any] = {}

    async def get_client(self, server_id: str | None = None) -> Any:
        if server_id is None:
            if self.default_client is not None:
                return self.default_client
            server_id = getattr(self.registry, "default_server_id", None)
        if not server_id:
            raise ConfigurationError("server_id is required when no default client is configured")
        if server_id in self._clients:
            return self._clients[server_id]

        server = await self.registry.get(server_id)
        if not server.enabled:
            raise ConfigurationError(f"ComfyUI server is disabled: {server_id}")

        token = server.token
        if not token and server.credential_ref and self.secret_resolver is not None:
            token = await self.secret_resolver.resolve(server.credential_ref)
        if not token and not server.allow_anonymous:
            raise ConfigurationError(
                f"ComfyUI server {server_id} has no token or resolvable credential_ref"
            )

        client = self.client_factory(server, token)
        self._clients[server_id] = client
        return client

    @staticmethod
    def _default_client_factory(server: ServerConfig, token: str | None) -> ComfyClient:
        return ComfyClient.from_server_config(server, token=token)

    async def aclose(self) -> None:
        clients = list(self._clients.values())
        if self.default_client is not None:
            clients.append(self.default_client)
        for client in clients:
            close = getattr(client, "aclose", None)
            if close is not None:
                await close()
        self._clients.clear()
