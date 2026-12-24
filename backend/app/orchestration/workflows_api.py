"""Workflow management routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.orchestration.auth import Principal, get_current_principal
from app.orchestration.deps import get_workflow_service
from app.orchestration.schemas import WorkflowCreate, WorkflowRead, WorkflowUpdate
from app.orchestration.workflows import WorkflowService

router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"])


@router.post("", response_model=WorkflowRead, status_code=201)
async def create_workflow(
    payload: WorkflowCreate,
    request: Request,
    service: WorkflowService = Depends(get_workflow_service),
    principal: Principal = Depends(get_current_principal),
):
    return service.create(payload, actor_id=principal.user_id)


@router.get("", response_model=list[WorkflowRead])
async def list_workflows(
    service: WorkflowService = Depends(get_workflow_service),
):
    return service.list()


@router.get("/{workflow_id}", response_model=WorkflowRead)
async def get_workflow(
    workflow_id: str,
    service: WorkflowService = Depends(get_workflow_service),
):
    return service.get(workflow_id)


@router.put("/{workflow_id}", response_model=WorkflowRead)
async def update_workflow(
    workflow_id: str,
    payload: WorkflowUpdate,
    service: WorkflowService = Depends(get_workflow_service),
):
    return service.update(workflow_id, payload)


@router.delete("/{workflow_id}", status_code=204)
async def delete_workflow(
    workflow_id: str,
    service: WorkflowService = Depends(get_workflow_service),
):
    service.delete(workflow_id)
