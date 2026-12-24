"""API for the one-sentence ComfyUI canvas."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.canvas.schemas import CanvasGenerateRequest, CanvasGenerateResponse
from app.canvas.service import CanvasService
from app.deps import get_db
from app.orchestration.auth import Principal, require_roles
from app.orchestration.errors import ConflictError
from app.orchestration.models import Server
from app.orchestration.schemas import ServerCreate, ServerRead, ServerUpdate
from app.orchestration.servers import ServerService

router = APIRouter(prefix="/api/v1/canvas", tags=["canvas"])

LOCAL_COMFY_URL = "http://127.0.0.1:8188"


@router.post("/generate", response_model=CanvasGenerateResponse)
async def generate(payload: CanvasGenerateRequest, session: Session = Depends(get_db)):
    return await CanvasService(session).generate(payload)


@router.post("/quick-connect")
async def quick_connect_local_comfy(
    session: Session = Depends(get_db),
    principal: Principal = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """One-click create/reuse a native server for local ComfyUI 8188."""
    service = ServerService(session)
    existing = session.scalar(
        select(Server).where(Server.base_url == LOCAL_COMFY_URL).limit(1)
    )
    created = False
    if existing is None:
        server = service.create(
            ServerCreate(
                name="本机 ComfyUI 8188",
                base_url=LOCAL_COMFY_URL,
                credential_ref=None,
                enabled=True,
                metadata={"provider_type": "native", "auto_created": True},
            ),
            actor_id=principal.user_id,
        )
        created = True
    else:
        server = existing
        metadata = dict(server.metadata_json or {})
        metadata["provider_type"] = "native"
        metadata.setdefault("auto_created", True)
        server = service.update(server.id, ServerUpdate(enabled=True, metadata=metadata))
    health = await service.health_check(server.id)
    return {
        "server": ServerRead.model_validate(server).model_dump(mode="json"),
        "health": health,
        "created": created,
    }