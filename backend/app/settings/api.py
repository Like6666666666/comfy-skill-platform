"""Admin API for model provider settings."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.deps import get_db
from app.orchestration.auth import require_roles
from app.settings.schemas import ProviderCreate, ProviderRead, ProviderTestResult, ProviderUpdate
from app.settings.service import ModelProviderService, mask_api_key

router = APIRouter(
    prefix="/api/v1/settings/model-providers",
    tags=["model-providers"],
    dependencies=[Depends(require_roles("admin"))],
)


def _to_read(provider) -> ProviderRead:
    return ProviderRead(
        id=provider.id,
        name=provider.name,
        vendor=provider.vendor,
        mode=provider.mode,
        base_url=provider.base_url,
        api_key_masked=mask_api_key(provider.api_key),
        has_api_key=bool(provider.api_key),
        default_model=provider.default_model,
        is_default=provider.is_default,
        enabled=provider.enabled,
        metadata=provider.metadata_json or {},
        created_at=provider.created_at,
        updated_at=provider.updated_at,
    )


@router.get("", response_model=list[ProviderRead])
def list_providers(session: Session = Depends(get_db)):
    return [_to_read(item) for item in ModelProviderService(session).list()]


@router.post("", response_model=ProviderRead, status_code=201)
def create_provider(payload: ProviderCreate, session: Session = Depends(get_db)):
    return _to_read(ModelProviderService(session).create(payload))


@router.get("/{provider_id}", response_model=ProviderRead)
def get_provider(provider_id: str, session: Session = Depends(get_db)):
    return _to_read(ModelProviderService(session).get(provider_id))


@router.put("/{provider_id}", response_model=ProviderRead)
def update_provider(provider_id: str, payload: ProviderUpdate, session: Session = Depends(get_db)):
    return _to_read(ModelProviderService(session).update(provider_id, payload))


@router.delete("/{provider_id}", status_code=204)
def delete_provider(provider_id: str, session: Session = Depends(get_db)):
    ModelProviderService(session).delete(provider_id)


@router.post("/{provider_id}/test", response_model=ProviderTestResult)
async def test_provider(provider_id: str, session: Session = Depends(get_db)):
    service = ModelProviderService(session)
    provider = service.get(provider_id)
    return await service.test_connection(provider)
