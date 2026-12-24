"""Model provider configuration and OpenAI-compatible chat calls."""

from __future__ import annotations

import time
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.orchestration.errors import ConflictError, NotFoundError, ValidationError
from app.settings.models import ModelProvider
from app.settings.schemas import ProviderCreate, ProviderTestResult, ProviderUpdate


def mask_api_key(api_key: str | None) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "****"
    return f"{api_key[:3]}****{api_key[-4:]}"


class ModelProviderService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self) -> list[ModelProvider]:
        return list(
            self.session.scalars(
                select(ModelProvider).order_by(ModelProvider.is_default.desc(), ModelProvider.created_at.desc())
            ).all()
        )

    def get(self, provider_id: str) -> ModelProvider:
        provider = self.session.get(ModelProvider, provider_id)
        if provider is None:
            raise NotFoundError(f"Model provider not found: {provider_id}")
        return provider

    def create(self, payload: ProviderCreate) -> ModelProvider:
        if payload.is_default:
            self._clear_defaults()
        provider = ModelProvider(
            name=payload.name,
            vendor=payload.vendor,
            mode=payload.mode,
            base_url=payload.base_url.rstrip("/"),
            api_key=payload.api_key or "",
            default_model=payload.default_model,
            is_default=payload.is_default,
            enabled=payload.enabled,
            metadata_json=payload.metadata,
        )
        self.session.add(provider)
        try:
            self.session.commit()
        except Exception as exc:
            self.session.rollback()
            raise ConflictError("Provider name already exists") from exc
        self.session.refresh(provider)
        return provider

    def update(self, provider_id: str, payload: ProviderUpdate) -> ModelProvider:
        provider = self.get(provider_id)
        data = payload.model_dump(exclude_unset=True)
        api_key = data.pop("api_key", None)
        if api_key is not None and api_key.strip():
            provider.api_key = api_key.strip()
        if "base_url" in data and data["base_url"]:
            data["base_url"] = data["base_url"].rstrip("/")
        if "metadata" in data:
            provider.metadata_json = data.pop("metadata") or {}
        if data.get("is_default"):
            self._clear_defaults(exclude_id=provider_id)
        for key, value in data.items():
            setattr(provider, key, value)
        self.session.commit()
        self.session.refresh(provider)
        return provider

    def delete(self, provider_id: str) -> None:
        provider = self.get(provider_id)
        self.session.delete(provider)
        self.session.commit()

    def resolve(self, provider_id: str | None = None) -> ModelProvider:
        if provider_id:
            provider = self.get(provider_id)
        else:
            provider = self.session.scalar(
                select(ModelProvider)
                .where(ModelProvider.enabled.is_(True))
                .order_by(ModelProvider.is_default.desc(), ModelProvider.created_at.desc())
                .limit(1)
            )
            if provider is None:
                raise ValidationError("尚未配置可用模型 Provider，请先在设置页添加 DeepSeek/火山/百炼或 New API。")
        if not provider.enabled:
            raise ValidationError(f"模型 Provider 已停用：{provider.name}")
        if not provider.base_url:
            raise ValidationError(f"模型 Provider 缺少 Base URL：{provider.name}")
        return provider

    async def chat_completion(
        self,
        provider: ModelProvider,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        temperature: float = 0.7,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] = "auto",
    ) -> dict[str, Any]:
        selected_model = model or provider.default_model
        if not selected_model:
            raise ValidationError(f"Provider {provider.name} 未配置默认模型")
        payload: dict[str, Any] = {
            "model": selected_model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        url = provider.base_url.rstrip("/") + "/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:1200]
            raise ValidationError(f"模型接口返回 {exc.response.status_code}: {detail}") from exc
        except httpx.HTTPError as exc:
            raise ValidationError(f"无法连接模型接口：{exc}") from exc

    async def test_connection(self, provider: ModelProvider) -> ProviderTestResult:
        started = time.perf_counter()
        headers = {"Accept": "application/json"}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        url = provider.base_url.rstrip("/") + "/models"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(url, headers=headers)
                latency = round((time.perf_counter() - started) * 1000, 2)
                if response.status_code >= 400:
                    return ProviderTestResult(
                        ok=False,
                        status=f"http_{response.status_code}",
                        latency_ms=latency,
                        message=response.text[:500],
                    )
                data = response.json()
                models = [item.get("id", "") for item in data.get("data", []) if isinstance(item, dict)]
                return ProviderTestResult(
                    ok=True,
                    status="ok",
                    latency_ms=latency,
                    models=[model for model in models if model],
                    message=f"连接成功，发现 {len(models)} 个模型",
                )
        except httpx.HTTPError as exc:
            return ProviderTestResult(ok=False, status="connection_error", message=str(exc)[:500])

    def _clear_defaults(self, *, exclude_id: str | None = None) -> None:
        query = select(ModelProvider).where(ModelProvider.is_default.is_(True))
        if exclude_id:
            query = query.where(ModelProvider.id != exclude_id)
        for provider in self.session.scalars(query).all():
            provider.is_default = False
