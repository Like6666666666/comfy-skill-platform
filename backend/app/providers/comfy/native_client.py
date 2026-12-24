"""Async client for native ComfyUI HTTP API on port 8188.

This client talks directly to ComfyUI's built-in endpoints:
- GET /system_stats
- POST /prompt
- GET /history/{prompt_id}
- GET /view

It does not require comfy-api-proxy. Native ComfyUI normally has no built-in
authentication, so this mode is intended for localhost or a trusted private
network. Do not expose port 8188 directly to the public internet.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import httpx

from .client import validate_workflow_graph
from .errors import (
    ComfyConnectionError,
    ComfyExecutionError,
    ComfyServerError,
    ComfyTimeoutError,
    ComfyWorkflowValidationError,
)
from .models import HealthStatus, OutputFile, utc_now_iso

_CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
}


class NativeComfyClient:
    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        *,
        connect_timeout: float = 5.0,
        read_timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(connect=connect_timeout, read=read_timeout, write=120.0, pool=5.0),
            headers=headers,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "NativeComfyClient":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    async def health_check(self) -> HealthStatus:
        started = time.perf_counter()
        try:
            response = await self._client.get("/system_stats")
            latency = round((time.perf_counter() - started) * 1000, 2)
            if response.status_code >= 400:
                return HealthStatus(
                    healthy=False,
                    status=f"http_{response.status_code}",
                    latency_ms=latency,
                    checked_at=utc_now_iso(),
                    error={"message": response.text[:500]},
                )
            data = response.json()
            system = data.get("system", {}) if isinstance(data, dict) else {}
            return HealthStatus(
                healthy=True,
                status="native_ok",
                latency_ms=latency,
                checked_at=utc_now_iso(),
                metadata={"comfyui_version": system.get("comfyui_version")} if isinstance(system, dict) else {},
            )
        except httpx.HTTPError as exc:
            return HealthStatus(
                healthy=False,
                status="connection_error",
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                checked_at=utc_now_iso(),
                error={"message": str(exc)},
            )

    async def get_object_info(self) -> dict[str, Any]:
        """Return ComfyUI node definitions, used to discover checkpoints."""
        response = await self._client.get("/object_info")
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {}

    async def list_checkpoints(self) -> list[str]:
        info = await self.get_object_info()
        return extract_checkpoint_names(info)

    async def submit_workflow(self, workflow: dict[str, Any], *, client_id: str | None = None) -> dict[str, Any]:
        validate_workflow_graph(workflow)
        payload = {"prompt": workflow, "client_id": client_id or str(uuid.uuid4())}
        try:
            response = await self._client.post("/prompt", json=payload)
        except httpx.HTTPError as exc:
            raise ComfyConnectionError(f"无法连接原生 ComfyUI：{exc}") from exc
        if response.status_code == 400:
            data = self._safe_json(response)
            raise ComfyWorkflowValidationError(
                "ComfyUI 拒绝了工作流",
                status_code=400,
                details=data if isinstance(data, dict) else {"raw": response.text[:1000]},
            )
        if response.status_code >= 400:
            raise ComfyServerError(
                f"ComfyUI 提交失败：HTTP {response.status_code}",
                status_code=response.status_code,
                details={"raw": response.text[:1000]},
            )
        data = self._safe_json(response)
        prompt_id = data.get("prompt_id")
        if not prompt_id:
            raise ComfyServerError("ComfyUI 响应缺少 prompt_id", details=data)
        return data

    async def get_history(self, prompt_id: str) -> dict[str, Any] | None:
        response = await self._client.get(f"/history/{prompt_id}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict):
            return data.get(prompt_id)
        return None

    async def wait_for_completion(
        self,
        prompt_id: str,
        *,
        timeout: float = 300.0,
        poll_interval: float = 1.5,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            entry = await self.get_history(prompt_id)
            if entry is not None:
                status = entry.get("status") or {}
                status_str = str(status.get("status_str") or "").lower()
                if status_str in {"error", "failed"}:
                    raise ComfyExecutionError(
                        "ComfyUI 工作流执行失败",
                        job_id=prompt_id,
                        details=status if isinstance(status, dict) else {},
                    )
                if status.get("completed") is True or status_str == "success":
                    return entry
            await asyncio.sleep(poll_interval)
        raise ComfyTimeoutError("等待 ComfyUI 输出超时", job_id=prompt_id)

    async def download_view(self, filename: str, subfolder: str = "", file_type: str = "output") -> bytes:
        params = {"filename": filename, "subfolder": subfolder, "type": file_type}
        response = await self._client.get("/view", params=params)
        response.raise_for_status()
        return response.content

    async def extract_outputs(self, history_entry: dict[str, Any]) -> list[OutputFile]:
        outputs: list[OutputFile] = []
        nodes = history_entry.get("outputs") or {}
        for node_id, node_output in nodes.items():
            if not isinstance(node_output, dict):
                continue
            for output_key in ("images", "gifs", "videos"):
                for item in node_output.get(output_key, []) or []:
                    if not isinstance(item, dict) or not item.get("filename"):
                        continue
                    filename = str(item["filename"])
                    subfolder = str(item.get("subfolder") or "")
                    file_type = str(item.get("type") or "output")
                    content = await self.download_view(filename, subfolder, file_type)
                    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
                    outputs.append(
                        OutputFile(
                            asset_id=uuid.uuid4().hex,
                            filename=filename,
                            content_type=_CONTENT_TYPES.get(suffix, "application/octet-stream"),
                            size_bytes=len(content),
                            content=content,
                            metadata={
                                "node_id": node_id,
                                "output_key": output_key,
                                "subfolder": subfolder,
                                "type": file_type,
                            },
                        )
                    )
        return outputs

    @staticmethod
    def _safe_json(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            return {"raw": response.text[:1000]}
        return data if isinstance(data, dict) else {"data": data}


def extract_checkpoint_names(object_info: dict[str, Any]) -> list[str]:
    """Extract available checkpoint names from ComfyUI /object_info."""
    node = object_info.get("CheckpointLoaderSimple")
    if not isinstance(node, dict):
        return []
    required = ((node.get("input") or {}).get("required") or {})
    spec = required.get("ckpt_name")
    if not isinstance(spec, list) or not spec:
        return []
    choices = spec[0]
    if isinstance(choices, list):
        return [str(item) for item in choices if isinstance(item, str) and item]
    if isinstance(choices, dict):
        # Some custom nodes expose a dict of {name: label}.
        return [str(item) for item in choices.keys()]
    return []
