"""Workflow metadata and controlled JSON storage service."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.orchestration.errors import ConflictError, NotFoundError, ValidationError
from app.orchestration.models import Workflow
from app.orchestration.schemas import WorkflowCreate, WorkflowUpdate
from app.skills.storage import WorkflowStorage


class WorkflowService:
    def __init__(self, session: Session, storage: WorkflowStorage) -> None:
        self.session = session
        self.storage = storage

    def create(self, payload: WorkflowCreate, *, actor_id: str | None = None) -> Workflow:
        if not isinstance(payload.workflow, dict) or not payload.workflow:
            raise ValidationError("workflow must be a non-empty JSON object")
        workflow = Workflow(
            name=payload.name,
            description=payload.description,
            workflow_json=payload.workflow,
            skill_id=payload.skill_id,
            source=payload.source,
            created_by=actor_id,
        )
        self.session.add(workflow)
        try:
            self.session.flush()
            workflow.workflow_path = self.storage.save_workflow(workflow.id, payload.workflow)
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise ConflictError("Workflow name already exists") from exc
        self.session.refresh(workflow)
        return workflow

    def list(self, *, limit: int = 100) -> list[Workflow]:
        return list(
            self.session.scalars(
                select(Workflow).order_by(Workflow.created_at.desc()).limit(min(limit, 500))
            ).all()
        )

    def get(self, workflow_id: str) -> Workflow:
        workflow = self.session.get(Workflow, workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow not found: {workflow_id}")
        return workflow

    def update(self, workflow_id: str, payload: WorkflowUpdate) -> Workflow:
        workflow = self.get(workflow_id)
        data = payload.model_dump(exclude_unset=True)
        if "workflow" in data:
            workflow_json = data.pop("workflow")
            if not isinstance(workflow_json, dict) or not workflow_json:
                raise ValidationError("workflow must be a non-empty JSON object")
            workflow.workflow_json = workflow_json
            workflow.workflow_path = self.storage.save_workflow(workflow.id, workflow_json)
            workflow.version += 1
        for key, value in data.items():
            setattr(workflow, key, value)
        self.session.commit()
        self.session.refresh(workflow)
        return workflow

    def delete(self, workflow_id: str) -> None:
        workflow = self.get(workflow_id)
        if workflow.workflow_path:
            try:
                self.storage.delete_workflow(workflow.workflow_path)
            except Exception:
                pass
        self.session.delete(workflow)
        self.session.commit()

    def read_json(self, workflow_id: str) -> dict[str, Any]:
        workflow = self.get(workflow_id)
        if workflow.workflow_path:
            return self.storage.read_workflow(workflow.workflow_path)
        return workflow.workflow_json
