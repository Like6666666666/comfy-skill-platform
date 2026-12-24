"""Async OpenAI-compatible client for New API / One API gateway."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

import httpx

from app.tokens.config import TokenGatewayConfig
from app.tokens.credentials import EnvGatewayCredentialProvider, GatewayCredentialProvider
from app.tokens.errors import (
    GatewayAuthenticationError,
    GatewayCircuitOpenError,
    GatewayConnectionError,
    GatewayQuotaExceededError,
    GatewayRateLimitError,
    GatewayRequestError,
    GatewayTimeoutError,
    GatewayUpstreamError,
    TokenGatewayError,
)
from app.tokens.security import redact_secret_text

logger = logging.getLogger("app.tokens.client")


class _CircuitBreaker:
    def __init__(self, failure_threshold: int, reset_seconds: float) -> None:
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self.failure_count = 0
        self.opened_at: float | None = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if time.monotonic() - self.opened_at >= self.reset_seconds:
            self.opened_at = None
            self.failure_count = 0
            return True
        return False

    def record_success(self) -> None:
        self.failure_count = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failure_count += 1
        if self.failure_count >= self.failure_threshold:
            self.opened_at = time.monotonic()


class TokenGatewayClient:
    """Call the gateway using OpenAI-compatible endpoints.

    The client never logs Authorization headers or resolved credentials.
    """

    def __init__(
        self,
        config: TokenGatewayConfig | None = None,
        credential_provider: GatewayCredentialProvider | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or TokenGatewayConfig.from_env()
        self.credential_provider = credential_provider or EnvGatewayCredentialProvider(
            self.config.api_key_env
        )
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._circuit = _CircuitBreaker(
            self.config.circuit_failure_threshold,
            self.config.circuit_reset_seconds,
        )

    async def __aenter__(self) -> "TokenGatewayClient":
        await self._ensure_client()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            timeout = httpx.Timeout(
                connect=self.config.connect_timeout,
                read=self.config.read_timeout,
                write=self.config.write_timeout,
                pool=self.config.pool_timeout,
            )
            self._client = httpx.AsyncClient(
                base_url=self.config.base_url,
                timeout=timeout,
                transport=self._transport,
            )
        return self._client

    async def chat_completion(
        self,
        payload: dict[str, Any],
        *,
        credential_ref: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(payload, dict) or not payload.get("model") or not payload.get("messages"):
            raise GatewayRequestError("chat_completion requires model and messages")
        return await self._request(
            "POST",
            "/v1/chat/completions",
            payload,
            credential_ref=credential_ref,
            request_id=request_id,
        )

    async def list_models(
        self,
        *,
        credential_ref: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/v1/models",
            None,
            credential_ref=credential_ref,
            request_id=request_id,
        )

    async def health_check(self, *, credential_ref: str | None = None) -> dict[str, Any]:
        data = await self.list_models(credential_ref=credential_ref)
        return {"status": "ok", "models": len(data.get("data", [])) if isinstance(data, dict) else None}

    async def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None,
        *,
        credential_ref: str | None,
        request_id: str | None,
    ) -> dict[str, Any]:
        if not self._circuit.allow():
            raise GatewayCircuitOpenError("Token gateway circuit breaker is open")

        credential = await self.credential_provider.resolve(credential_ref)
        headers = {
            "Authorization": f"Bearer {credential}",
            "Content-Type": "application/json",
            "X-Request-Id": request_id or "",
        }
        client = await self._ensure_client()
        last_error: TokenGatewayError | None = None

        for attempt in range(self.config.max_retries + 1):
            try:
                response = await client.request(method, path, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                last_error = GatewayTimeoutError(
                    "Token gateway request timed out", details={"path": path}
                )
            except httpx.ConnectError as exc:
                last_error = GatewayConnectionError(
                    "Token gateway connection failed", details={"path": path}
                )
            except httpx.HTTPError as exc:
                last_error = GatewayConnectionError(
                    "Token gateway request failed", details={"path": path}
                )
            else:
                if 200 <= response.status_code < 300:
                    self._circuit.record_success()
                    try:
                        return response.json()
                    except ValueError as exc:
                        raise GatewayUpstreamError(
                            "Token gateway returned invalid JSON", details={"path": path}
                        ) from exc

                last_error = self._map_http_error(response, path)
                if not last_error.retryable or attempt == self.config.max_retries:
                    if last_error.retryable:
                        self._circuit.record_failure()
                    raise last_error

            if last_error is not None and last_error.retryable:
                self._circuit.record_failure()
                if attempt < self.config.max_retries:
                    delay = min(
                        self.config.retry_base_delay * (2**attempt),
                        self.config.retry_max_delay,
                    )
                    logger.warning(
                        "token gateway request failed; retrying",
                        extra={"path": path, "attempt": attempt + 1, "error_code": last_error.code},
                    )
                    await asyncio.sleep(delay)
                continue

            raise last_error or GatewayUpstreamError("Token gateway request failed")

        raise last_error or GatewayUpstreamError("Token gateway request failed")

    def _map_http_error(self, response: httpx.Response, path: str) -> TokenGatewayError:
        body = self._safe_json(response)
        message = self._extract_error_message(body) or response.text[:500] or f"HTTP {response.status_code}"
        message = redact_secret_text(message)
        details = {"path": path, "http_status": response.status_code}

        if response.status_code in (401, 403):
            return GatewayAuthenticationError(message, details=details)
        if response.status_code == 402 or self._is_quota_error(body, message):
            return GatewayQuotaExceededError(message, details=details)
        if response.status_code == 429:
            return GatewayRateLimitError(message, details=details)
        if response.status_code in (408, 504):
            return GatewayTimeoutError(message, details=details)
        if response.status_code >= 500:
            return GatewayUpstreamError(message, details=details)
        return GatewayRequestError(message, details=details)

    @staticmethod
    def _safe_json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return {}

    @staticmethod
    def _extract_error_message(body: Any) -> str:
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])
            if body.get("message"):
                return str(body["message"])
            if error:
                return str(error)
        return ""

    @staticmethod
    def _is_quota_error(body: Any, message: str) -> bool:
        text = message.lower()
        if isinstance(body, dict):
            text = f"{text} {json.dumps(body, ensure_ascii=False).lower()}"
        keywords = (
            "insufficient_quota",
            "quota_exceeded",
            "insufficient balance",
            "balance is insufficient",
            "额度不足",
            "余额不足",
        )
        return any(keyword in text for keyword in keywords)
