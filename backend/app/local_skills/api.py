"""API for importing and managing local Skill packages."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.deps import get_db
from app.local_skills.schemas import LocalSkillEnabledUpdate, LocalSkillRead
from app.local_skills.service import LocalSkillService

router = APIRouter(prefix="/api/v1/local-skills/packages", tags=["local-skills"])


def _to_read(package) -> LocalSkillRead:
    return LocalSkillRead(
        id=package.id,
        name=package.name,
        description=package.description,
        version=package.version,
        source_filename=package.source_filename,
        manifest_json=package.manifest_json or {},
        skill_markdown=package.skill_markdown or "",
        workflow_json=package.workflow_json,
        has_workflow=bool(package.workflow_json),
        enabled=package.enabled,
        created_at=package.created_at,
        updated_at=package.updated_at,
    )


@router.get("", response_model=list[LocalSkillRead])
def list_packages(session: Session = Depends(get_db)):
    return [_to_read(item) for item in LocalSkillService(session).list()]


@router.post("", response_model=LocalSkillRead, status_code=201)
async def import_package(
    file: UploadFile = File(...),
    enabled: bool = Form(True),
    session: Session = Depends(get_db),
):
    package = await LocalSkillService(session).import_package(file, enabled=enabled)
    return _to_read(package)


@router.get("/{package_id}", response_model=LocalSkillRead)
def get_package(package_id: str, session: Session = Depends(get_db)):
    return _to_read(LocalSkillService(session).get(package_id))


@router.patch("/{package_id}/enabled", response_model=LocalSkillRead)
def set_package_enabled(
    package_id: str,
    payload: LocalSkillEnabledUpdate,
    session: Session = Depends(get_db),
):
    return _to_read(LocalSkillService(session).set_enabled(package_id, payload.enabled))


@router.delete("/{package_id}", status_code=204)
def delete_package(package_id: str, session: Session = Depends(get_db)):
    LocalSkillService(session).delete(package_id)
