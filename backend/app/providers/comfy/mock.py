"""In-memory mock ComfyUI client for local development and tests."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

from .client import validate_workflow_graph
from .errors import ComfyJobNotFoundError, ComfyTimeoutError
from .models import (
    TERMINAL_STATUSES,
    HealthStatus,
    JobResult,
    JobTimings,
    OutputFile,
    utc_now_iso,
)


class MockComfyClient:
    """A deterministic in-memory implementation of the ComfyClient contract."""

    def __init__(
        self,
        *,
        base_url: str = "mock://comfy-api-proxy",
        token: str = "mock-token",
        auto_advance: bool = True,
        default_outputs: list[OutputFile] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.base_url = base_url
        self.token = token
        self.auto_advance = auto_advance
        self.default_outputs = default_outputs or [
            OutputFile(
                asset_id="mock-asset-1",
                filename="mock-output.png",
                url="/api/v2/assets/mock-asset-1/content",
                content_type="image/png",
                size_bytes=4,
            )
        ]
        self._sleep = sleep or asyncio.sleep
        self._jobs: dict[str, JobResult] = {}
        self._assets: dict[str, bytes] = {"mock-asset-1": b"png-mock"}

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> "MockComfyClient":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    async def health_check(self) -> HealthStatus:
        return HealthStatus(healthy=True, status="mock", latency_ms=0.1, checked_at=utc_now_iso())

    async def check_connectivity(self) -> HealthStatus:
        return await self.health_check()

    async def submit_workflow(
        self,
        workflow: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        extra_data: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> JobResult:
        validate_workflow_graph(workflow)
        job_id = f"mock-job-{uuid.uuid4().hex[:12]}"
        result = JobResult(
            job_id=job_id,
            status="queued",
            timings=JobTimings(submitted_at=utc_now_iso()),
            raw={"idempotency_key": idempotency_key, "metadata": metadata},
        )
        self._jobs[job_id] = result
        return result

    async def get_job(self, job_id: str) -> JobResult:
        result = self._jobs.get(job_id)
        if result is None:
            raise ComfyJobNotFoundError(f"Mock job not found: {job_id}", job_id=job_id)
        if self.auto_advance and result.status == "queued":
            result.status = "running"
            result.timings.started_at = utc_now_iso()
        elif self.auto_advance and result.status == "running":
            result.status = "succeeded"
            result.outputs = list(self.default_outputs)
            result.timings.finished_at = utc_now_iso()
            result.timings.duration_seconds = 0.01
        result.timings.poll_count += 1
        result.timings.last_polled_at = utc_now_iso()
        return result

    async def wait_for_job(
        self,
        job_id: str,
        *,
        timeout: float | None = 30.0,
        poll_interval: float | None = 0.01,
        poll_max_interval: float | None = 0.05,
        on_event: Callable[[JobResult], Awaitable[None]] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> JobResult:
        sleep_fn = sleep or self._sleep
        deadline = asyncio.get_running_loop().time() + (timeout or 30.0)
        interval = poll_interval or 0.01
        while True:
            result = await self.get_job(job_id)
            if on_event is not None:
                await on_event(result)
            if result.status in TERMINAL_STATUSES:
                return result
            if asyncio.get_running_loop().time() >= deadline:
                raise ComfyTimeoutError(
                    f"Mock job timed out: {job_id}", job_id=job_id, last_result=result
                )
            await sleep_fn(interval)
            interval = min(interval * 2, poll_max_interval or interval)

    async def stream_job_events(self, job_id: str) -> Any:
        raise NotImplementedError("Mock SSE/WebSocket streaming is reserved")

    async def cancel_job(self, job_id: str) -> JobResult:
        result = self._jobs.get(job_id)
        if result is None:
            raise ComfyJobNotFoundError(f"Mock job not found: {job_id}", job_id=job_id)
        result.status = "canceled"
        result.timings.finished_at = utc_now_iso()
        return result

    async def list_outputs(self, job_id: str) -> list[OutputFile]:
        return (await self.get_job(job_id)).outputs

    async def download_asset(
        self,
        asset_id: str,
        *,
        dest_path: str | Path | None = None,
    ) -> OutputFile:
        content = self._assets.get(asset_id, b"mock-asset")
        output = OutputFile(
            asset_id=asset_id,
            filename=f"{asset_id}.bin",
            url=f"/api/v2/assets/{asset_id}/content",
            content_type="application/octet-stream",
            size_bytes=len(content),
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
        await self.get_job(job_id)
        return await self.download_asset(asset_id, dest_path=dest_path)

    def set_job_status(
        self,
        job_id: str,
        status: str,
        *,
        outputs: list[OutputFile] | None = None,
        error: dict[str, Any] | None = None,
    ) -> JobResult:
        result = self._jobs.get(job_id)
        if result is None:
            raise ComfyJobNotFoundError(f"Mock job not found: {job_id}", job_id=job_id)
        result.status = status
        if outputs is not None:
            result.outputs = outputs
        if error is not None:
            result.error = error
        if status in TERMINAL_STATUSES:
            result.timings.finished_at = utc_now_iso()
        return result
