"""Persistent ComfyUI server registry and health checks."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.orchestration.errors import ConflictError, NotFoundError, ValidationError
from app.orchestration.models import Server
from app.orchestration.schemas import ServerCreate, ServerUpdate
from app.providers.comfy.client import ComfyClient
from app.providers.comfy.native_client import NativeComfyClient
from app.tokens.credentials import EnvGatewayCredentialProvider


class ServerService:
    def __init__(self, session: Session, credential_provider=None) -> None:
        self.session = session
        self.credential_provider = credential_provider or EnvGatewayCredentialProvider(
            "COMFY_API_TOKEN"
        )

    def create(self, payload: ServerCreate, *, actor_id: str | None = None) -> Server:
        if not payload.base_url.startswith(("http://", "https://")):
            raise ValidationError("base_url must start with http:// or https://")
        server = Server(
            name=payload.name,
            base_url=payload.base_url.rstrip("/"),
            credential_ref=payload.credential_ref,
            enabled=payload.enabled,
            metadata_json=payload.metadata,
            created_by=actor_id,
        )
        self.session.add(server)
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise ConflictError("Server name already exists") from exc
        self.session.refresh(server)
        return server

    def list(self, *, limit: int = 100) -> list[Server]:
        return list(
            self.session.scalars(select(Server).order_by(Server.created_at.desc()).limit(min(limit, 500))).all()
        )

    def get(self, server_id: str) -> Server:
        server = self.session.get(Server, server_id)
        if server is None:
            raise NotFoundError(f"Server not found: {server_id}")
        return server

    def update(self, server_id: str, payload: ServerUpdate) -> Server:
        server = self.get(server_id)
        data = payload.model_dump(exclude_unset=True)
        if "base_url" in data and data["base_url"]:
            data["base_url"] = data["base_url"].rstrip("/")
        if "metadata" in data:
            server.metadata_json = data.pop("metadata") or {}
        for key, value in data.items():
            setattr(server, key, value)
        self.session.commit()
        self.session.refresh(server)
        return server

    def delete(self, server_id: str) -> None:
        server = self.get(server_id)
        self.session.delete(server)
        self.session.commit()

    async def health_check(self, server_id: str) -> dict:
        server = self.get(server_id)
        token = None
        if server.credential_ref:
            token = await self.credential_provider.resolve(server.credential_ref)
        metadata = server.metadata_json or {}
        if metadata.get("provider_type") == "native":
            client = NativeComfyClient(
                server.base_url,
                token,
                connect_timeout=5.0,
                read_timeout=15.0,
            )
        else:
            client = ComfyClient(
                server.base_url,
                token,
                allow_anonymous=not bool(token),
                max_retries=0,
                connect_timeout=5.0,
                read_timeout=15.0,
            )
        try:
            health = await client.health_check()
        finally:
            await client.aclose()

        server.status = "healthy" if health.healthy else "unhealthy"
        server.last_checked_at = datetime.now(timezone.utc)
        self.session.commit()
        return {
            "server_id": server.id,
            "healthy": health.healthy,
            "status": health.status,
            "latency_ms": health.latency_ms,
            "checked_at": health.checked_at,
            "error": health.error,
        }
