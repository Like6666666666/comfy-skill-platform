"""ComfyUI server registry routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.orchestration.auth import Principal, require_roles
from app.orchestration.deps import get_server_service
from app.orchestration.schemas import ServerCreate, ServerHealth, ServerRead, ServerUpdate
from app.orchestration.servers import ServerService

router = APIRouter(prefix="/api/v1/servers", tags=["servers"])


@router.post("", response_model=ServerRead, status_code=201)
async def create_server(
    payload: ServerCreate,
    service: ServerService = Depends(get_server_service),
    principal: Principal = Depends(require_roles("admin")),
):
    return service.create(payload, actor_id=principal.user_id)


@router.get("", response_model=list[ServerRead])
async def list_servers(service: ServerService = Depends(get_server_service)):
    return service.list()


@router.get("/{server_id}", response_model=ServerRead)
async def get_server(server_id: str, service: ServerService = Depends(get_server_service)):
    return service.get(server_id)


@router.put("/{server_id}", response_model=ServerRead)
async def update_server(
    server_id: str,
    payload: ServerUpdate,
    service: ServerService = Depends(get_server_service),
    principal: Principal = Depends(require_roles("admin")),
):
    return service.update(server_id, payload)


@router.delete("/{server_id}", status_code=204)
async def delete_server(
    server_id: str,
    service: ServerService = Depends(get_server_service),
    principal: Principal = Depends(require_roles("admin")),
):
    service.delete(server_id)


@router.post("/{server_id}/health", response_model=ServerHealth)
async def check_server_health(
    server_id: str,
    service: ServerService = Depends(get_server_service),
    principal: Principal = Depends(require_roles("admin")),
):
    return await service.health_check(server_id)
