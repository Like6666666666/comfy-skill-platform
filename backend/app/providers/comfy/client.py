"""Async ComfyUI client for comfy-api-proxy Comfy API v2."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote, unquote

import httpx

from .config import ComfyClientConfig, ServerConfig
from .errors import (
    ComfyAuthenticationError,
    ComfyClientError,
    ComfyConnectionError,
    ComfyExecutionError,
    ComfyJobNotFoundError,
    ComfyRateLimitError,
    ComfyServerError,
    ComfyTimeoutError,
    ComfyWorkflowValidationError,
    ConfigurationError,
)
from .models import (
    TERMINAL_STATUSES,
    HealthStatus,
    JobResult,
    JobTimings,
    OutputFile,
    normalize_status,
    utc_now_iso,
)

logger = logging.getLogger("app.providers.comfy.client")

_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_FILENAME_RE = re.compile(r"""filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?""", re.IGNORECASE)


def validate_workflow_graph(workflow: Any) -> dict[str, Any]:
    """Validate the minimal ComfyUI API-format graph shape.

    The proxy performs authoritative validation; this local check gives a fast,
    stable error before an HTTP request is sent.
    """
    if not isinstance(workflow, dict) or not workflow:
        raise ComfyWorkflowValidationError("workflow must be a non-empty JSON object")

    has_node = any(
        isinstance(node, dict) and "class_type" in node for node in workflow.values()
    )
    if not has_node:
        raise ComfyWorkflowValidationError(
            "workflow must be ComfyUI API format: node id keys mapped to objects containing class_type"
        )
    return workflow


class ComfyClient:
    """Async client for a comfy-api-proxy endpoint.

    The client always sends the configured bearer token when one is available.
    Tokens are only held in memory and are never written to logs or exception text.
    """

    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        *,
        connect_timeout: float = 5.0,
        read_timeout: float = 30.0,
        write_timeout: float = 30.0,
        pool_timeout: float = 5.0,
        max_retries: int = 3,
        retry_base_delay: float = 0.5,
        retry_max_delay: float = 10.0,
        poll_interval: float = 2.0,
        poll_max_interval: float = 10.0,
        job_timeout: float = 300.0,
        allow_anonymous: bool = False,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self.config = ComfyClientConfig(
            base_url=base_url,
            token=token,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
            write_timeout=write_timeout,
            pool_timeout=pool_timeout,
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
            retry_max_delay=retry_max_delay,
            poll_interval=poll_interval,
            poll_max_interval=poll_max_interval,
            job_timeout=job_timeout,
            allow_anonymous=allow_anonymous,
        )
        headers = {"Accept": "application/json"}
        if self.config.token:
            headers["Authorization"] = f"Bearer {self.config.token}"
        self._client = httpx.AsyncClient(
            base_url=self.config.base_url,
            timeout=httpx.Timeout(
                connect=self.config.connect_timeout,
                read=self.config.read_timeout,
                write=self.config.write_timeout,
                pool=self.config.pool_timeout,
            ),
            headers=headers,
            transport=transport,
        )
        self._sleep = sleep or asyncio.sleep
        self._monotonic = monotonic or time.monotonic

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "ComfyClient":
        config = ComfyClientConfig.from_env(environ)
        return cls(
            config.base_url,
            config.token,
            connect_timeout=config.connect_timeout,
            read_timeout=config.read_timeout,
            write_timeout=config.write_timeout,
            pool_timeout=config.pool_timeout,
            max_retries=config.max_retries,
            retry_base_delay=config.retry_base_delay,
            retry_max_delay=config.retry_max_delay,
            poll_interval=config.poll_interval,
            poll_max_interval=config.poll_max_interval,
            job_timeout=config.job_timeout,
            allow_anonymous=config.allow_anonymous,
        )

    @classmethod
    def from_server_config(
        cls,
        server: ServerConfig,
        *,
        token: str | None = None,
        **overrides: Any,
    ) -> "ComfyClient":
        resolved_token = token or server.token
        kwargs: dict[str, Any] = {
            "connect_timeout": server.connect_timeout,
            "read_timeout": server.read_timeout,
            "write_timeout": server.write_timeout,
            "pool_timeout": server.pool_timeout,
            "max_retries": server.max_retries,
            "retry_base_delay": server.retry_base_delay,
            "retry_max_delay": server.retry_max_delay,
            "poll_interval": server.poll_interval,
            "poll_max_interval": server.poll_max_interval,
            "job_timeout": server.job_timeout,
            "allow_anonymous": server.allow_anonymous,
        }
        kwargs.update({key: value for key, value in overrides.items() if value is not None})
        return cls(server.base_url, resolved_token, **kwargs)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "ComfyClient":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    async def health_check(self) -> HealthStatus:
        started = time.perf_counter()
        try:
            response = await self._request("GET", "/api/v2/health", retryable=False)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            data = self._safe_json(response)
            status = str(data.get("status") or response.status_code)
            return HealthStatus(
                healthy=200 <= response.status_code < 300,
                status=status,
                latency_ms=latency_ms,
                checked_at=utc_now_iso(),
            )
        except ComfyClientError as exc:
            return HealthStatus(
                healthy=False,
                status="error",
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                checked_at=utc_now_iso(),
                error=exc.to_dict(),
            )

    async def check_connectivity(self) -> HealthStatus:
        status = await self.health_check()
        if status.healthy:
            return status
        error = status.error or {}
        code = error.get("code")
        message = error.get("message") or "ComfyUI proxy health check failed"
        error_class = {
            "authentication_failed": ComfyAuthenticationError,
            "workflow_validation_failed": ComfyWorkflowValidationError,
            "job_not_found": ComfyJobNotFoundError,
            "rate_limited": ComfyRateLimitError,
            "server_error": ComfyServerError,
        }.get(code, ComfyConnectionError)
        raise error_class(message, details=error)

    async def submit_workflow(
        self,
        workflow: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        extra_data: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> JobResult:
        validate_workflow_graph(workflow)
        payload: dict[str, Any] = {"workflow": workflow}
        if extra_data:
            # The proxy accepts only this closed partner-auth field.
            if "api_key_comfy_org" in extra_data:
                payload["extra_data"] = {
                    "api_key_comfy_org": extra_data["api_key_comfy_org"]
                }
        if metadata is not None:
            if not isinstance(metadata, dict):
                raise ConfigurationError("metadata must be an object")
            payload["metadata"] = metadata

        key = idempotency_key or str(uuid.uuid4())
        response = await self._request(
            "POST",
            "/api/v2/jobs",
            json=payload,
            headers={"Idempotency-Key": key},
        )
        data = self._safe_json(response)
        result = self._parse_job(data)
        if not result.job_id:
            raise ComfyServerError(
                "ComfyUI proxy response did not include a job id",
                status_code=response.status_code,
            )
        if not result.timings.submitted_at:
            result.timings.submitted_at = utc_now_iso()
        logger.debug("Submitted ComfyUI job", extra={"job_id": result.job_id})
        return result

    async def get_job(self, job_id: str) -> JobResult:
        normalized_id = self._validate_job_id(job_id)
        response = await self._request("GET", f"/api/v2/jobs/{normalized_id}")
        return self._parse_job(self._safe_json(response), job_id=normalized_id)

    async def wait_for_job(
        self,
        job_id: str,
        *,
        timeout: float | None = None,
        poll_interval: float | None = None,
        poll_max_interval: float | None = None,
        on_event: Callable[[JobResult], Awaitable[None]] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        raise_on_failure: bool = False,
    ) -> JobResult:
        normalized_id = self._validate_job_id(job_id)
        sleep_fn = sleep or self._sleep
        deadline = self._monotonic() + (
            self.config.job_timeout if timeout is None else timeout
        )
        interval = self.config.poll_interval if poll_interval is None else poll_interval
        max_interval = (
            self.config.poll_max_interval if poll_max_interval is None else poll_max_interval
        )

        while True:
            result = await self.get_job(normalized_id)
            if on_event is not None:
                await on_event(result)
            if result.status in TERMINAL_STATUSES:
                if result.status == "failed" and raise_on_failure:
                    raise ComfyExecutionError(
                        result.error.get("message", "ComfyUI job failed")
                        if result.error
                        else "ComfyUI job failed",
                        job_id=normalized_id,
                        details=result.error,
                    )
                return result

            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise ComfyTimeoutError(
                    f"Timed out waiting for ComfyUI job {normalized_id}",
                    job_id=normalized_id,
                    last_result=result,
                )
            await sleep_fn(min(interval, remaining))
            interval = min(interval * 2, max_interval)

    async def stream_job_events(self, job_id: str) -> Any:
        """Reserved for SSE/WebSocket event streaming.

        Polling via :meth:`wait_for_job` is the supported source of truth in this
        iteration. The proxy exposes ``GET /api/v2/jobs/{id}/events`` for a future
        SSE adapter; this method intentionally does not implement streaming yet.
        """
        raise NotImplementedError(
            "SSE/WebSocket event streaming is reserved; use wait_for_job polling"
        )

    async def cancel_job(self, job_id: str) -> JobResult:
        normalized_id = self._validate_job_id(job_id)
        response = await self._request("POST", f"/api/v2/jobs/{normalized_id}/cancel")
        result = self._parse_job(self._safe_json(response), job_id=normalized_id)
        if result.status == "unknown":
            result.status = "canceled"
        logger.debug("Canceled ComfyUI job", extra={"job_id": normalized_id})
        return result

    async def list_outputs(self, job_id: str) -> list[OutputFile]:
        result = await self.get_job(job_id)
        return result.outputs

    async def download_asset(
        self,
        asset_id: str,
        *,
        dest_path: str | Path | None = None,
    ) -> OutputFile:
        normalized_id = quote(str(asset_id).strip(), safe="")
        if not normalized_id:
            raise ConfigurationError("asset_id is required")
        response = await self._request(
            "GET",
            f"/api/v2/assets/{normalized_id}/content",
        )
        content = response.content
        filename = self._filename_from_disposition(
            response.headers.get("content-disposition"), normalized_id
        )
        output = OutputFile(
            asset_id=normalized_id,
            filename=filename,
            url=f"/api/v2/assets/{normalized_id}/content",
            content_type=response.headers.get("content-type"),
            size_bytes=int(response.headers.get("content-length") or len(content)),
            content=None if dest_path else content,
        )
        if dest_path is not None:
            path = Path(dest_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            output.metadata["dest_path"] = str(path)
        return output

    async def download_job_output(
        self,
        job_id: str,
        asset_id: str,
        *,
        dest_path: str | Path | None = None,
    ) -> OutputFile:
        # Verify the job exists and is accessible before downloading its asset.
        await self.get_job(job_id)
        return await self.download_asset(asset_id, dest_path=dest_path)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        headers: dict[str, str] | None = None,
        retryable: bool = True,
    ) -> httpx.Response:
        last_error: ComfyClientError | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                response = await self._client.request(
                    method,
                    path,
                    params=params,
                    json=json,
                    headers=headers,
                )
            except httpx.TimeoutException as exc:
                last_error = ComfyConnectionError(
                    f"ComfyUI request timed out: {method} {path}",
                    details={"error_type": type(exc).__name__},
                )
            except httpx.TransportError as exc:
                last_error = ComfyConnectionError(
                    f"Failed to connect to ComfyUI proxy: {method} {path}",
                    details={"error_type": type(exc).__name__},
                )
            else:
                if response.status_code in _RETRYABLE_STATUS and attempt < self.config.max_retries:
                    delay = self._retry_delay(response, attempt)
                    logger.debug(
                        "Retrying ComfyUI request",
                        extra={"method": method, "path": path, "attempt": attempt + 1},
                    )
                    await self._sleep(delay)
                    continue
                self._raise_for_status(response)
                return response

            if attempt < self.config.max_retries and retryable:
                delay = min(
                    self.config.retry_base_delay * (2**attempt),
                    self.config.retry_max_delay,
                )
                await self._sleep(delay)
                continue
            raise last_error or ComfyConnectionError("ComfyUI request failed")

        raise last_error or ComfyConnectionError("ComfyUI request failed")

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                pass
        return min(
            self.config.retry_base_delay * (2**attempt),
            self.config.retry_max_delay,
        )

    def _raise_for_status(self, response: httpx.Response) -> None:
        if 200 <= response.status_code < 300:
            return
        data = self._safe_json(response)
        message = self._extract_error_message(response, data)
        status_code = response.status_code
        details = {"response": data} if isinstance(data, dict) else {}

        if status_code in {401, 403}:
            raise ComfyAuthenticationError(message, status_code=status_code, details=details)
        if status_code in {400, 422}:
            raise ComfyWorkflowValidationError(message, status_code=status_code, details=details)
        if status_code == 404:
            raise ComfyJobNotFoundError(message, status_code=status_code, details=details)
        if status_code == 429:
            raise ComfyRateLimitError(message, status_code=status_code, details=details)
        if status_code >= 500:
            raise ComfyServerError(message, status_code=status_code, details=details)
        raise ComfyClientError(message, status_code=status_code, details=details)

    @staticmethod
    def _safe_json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except (json.JSONDecodeError, ValueError):
            return {"raw_text": response.text[:500]}

    @staticmethod
    def _extract_error_message(response: httpx.Response, data: Any) -> str:
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                return str(error.get("message") or error.get("code") or response.text[:300])
            if isinstance(error, str) and error:
                return error
            detail = data.get("detail")
            if isinstance(detail, str) and detail:
                return detail
            if isinstance(detail, dict):
                return str(detail.get("message") or detail.get("code") or response.text[:300])
        return f"ComfyUI proxy returned HTTP {response.status_code}"

    @staticmethod
    def _validate_job_id(job_id: str) -> str:
        normalized = str(job_id or "").strip()
        if not normalized:
            raise ConfigurationError("job_id is required")
        return normalized

    @staticmethod
    def _filename_from_disposition(header: str | None, fallback: str) -> str:
        if not header:
            return fallback
        match = _FILENAME_RE.search(header)
        if not match:
            return fallback
        return unquote(match.group(1).strip('"')) or fallback

    def _parse_job(self, data: Any, *, job_id: str | None = None) -> JobResult:
        if not isinstance(data, dict):
            raise ComfyServerError("ComfyUI proxy returned a non-object job response")

        payload = data
        for wrapper_key in ("job", "data"):
            candidate = payload.get(wrapper_key)
            if isinstance(candidate, dict):
                payload = candidate
                break

        resolved_id = str(
            payload.get("id")
            or payload.get("job_id")
            or payload.get("jobId")
            or job_id
            or ""
        )
        status = normalize_status(payload.get("status") or payload.get("state"))
        outputs = self._parse_outputs(payload)
        error = self._parse_error(payload, status)
        timings = self._parse_timings(payload)
        return JobResult(
            job_id=resolved_id,
            status=status,
            outputs=outputs,
            error=error,
            timings=timings,
            external_status=str(payload.get("status") or payload.get("state") or ""),
            raw=data,
        )

    @staticmethod
    def _parse_outputs(payload: dict[str, Any]) -> list[OutputFile]:
        candidates: list[Any] = []
        for key in ("outputs", "assets"):
            value = payload.get(key)
            if isinstance(value, list):
                candidates.extend(value)
        result = payload.get("result")
        if isinstance(result, dict) and isinstance(result.get("outputs"), list):
            candidates.extend(result["outputs"])

        outputs: list[OutputFile] = []
        for item in candidates:
            if isinstance(item, str):
                outputs.append(OutputFile(asset_id=item, url=item))
                continue
            if not isinstance(item, dict):
                continue
            asset_id = str(
                item.get("asset_id") or item.get("output_id") or item.get("id") or ""
            )
            metadata = {
                key: value
                for key, value in item.items()
                if key not in {
                    "asset_id",
                    "output_id",
                    "id",
                    "filename",
                    "url",
                    "content_type",
                    "mime_type",
                    "size_bytes",
                    "size",
                    "sha256",
                    "hash",
                }
            }
            outputs.append(
                OutputFile(
                    asset_id=asset_id,
                    filename=item.get("filename") or item.get("name"),
                    url=item.get("url") or item.get("content_url"),
                    content_type=item.get("content_type") or item.get("mime_type"),
                    size_bytes=item.get("size_bytes") or item.get("size"),
                    sha256=item.get("sha256") or item.get("hash"),
                    metadata=metadata,
                )
            )
        return outputs

    @staticmethod
    def _parse_error(payload: dict[str, Any], status: str) -> dict[str, Any] | None:
        error = payload.get("error")
        if isinstance(error, dict):
            return {
                "code": error.get("code") or "execution_failed",
                "message": error.get("message") or "ComfyUI job failed",
                "details": {
                    key: value
                    for key, value in error.items()
                    if key not in {"code", "message"}
                },
            }
        if isinstance(error, str) and error:
            return {"code": "execution_failed", "message": error}
        if status == "failed":
            return {"code": "execution_failed", "message": "ComfyUI job failed"}
        return None

    @staticmethod
    def _parse_timings(payload: dict[str, Any]) -> JobTimings:
        raw = payload.get("timings")
        raw = raw if isinstance(raw, dict) else {}

        def first_value(*keys: str) -> Any:
            for key in keys:
                if payload.get(key) is not None:
                    return payload[key]
                if raw.get(key) is not None:
                    return raw[key]
            return None

        duration = first_value("duration_seconds", "duration")
        try:
            duration_value = float(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration_value = None
        poll_count = first_value("poll_count") or 0
        try:
            poll_count_value = int(poll_count)
        except (TypeError, ValueError):
            poll_count_value = 0

        return JobTimings(
            submitted_at=first_value("submitted_at", "created_at"),
            started_at=first_value("started_at"),
            finished_at=first_value("finished_at", "completed_at"),
            duration_seconds=duration_value,
            poll_count=poll_count_value,
            last_polled_at=utc_now_iso(),
        )
