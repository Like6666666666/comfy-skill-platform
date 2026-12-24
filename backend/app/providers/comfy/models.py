"""Standardized result models for ComfyUI jobs and assets."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"


TERMINAL_STATUSES = {
    JobStatus.SUCCEEDED.value,
    JobStatus.FAILED.value,
    JobStatus.CANCELED.value,
    JobStatus.TIMEOUT.value,
}

_SUCCESS_VALUES = {"succeeded", "success", "completed", "complete", "done"}
_FAILED_VALUES = {"failed", "failure", "error", "errored"}
_CANCELED_VALUES = {"canceled", "cancelled", "stopped"}
_RUNNING_VALUES = {"running", "processing", "executing", "in_progress"}
_QUEUED_VALUES = {"queued", "pending", "waiting", "submitted"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_status(value: Any) -> str:
    """Normalize proxy/ComfyUI status variants to the platform contract."""
    if value is None:
        return JobStatus.UNKNOWN.value
    status = str(value).strip().lower()
    if status in _SUCCESS_VALUES:
        return JobStatus.SUCCEEDED.value
    if status in _FAILED_VALUES:
        return JobStatus.FAILED.value
    if status in _CANCELED_VALUES:
        return JobStatus.CANCELED.value
    if status in _RUNNING_VALUES:
        return JobStatus.RUNNING.value
    if status in _QUEUED_VALUES:
        return JobStatus.QUEUED.value
    return JobStatus.UNKNOWN.value


@dataclass
class OutputFile:
    """A normalized job output or downloaded asset."""

    asset_id: str
    filename: str | None = None
    url: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    content: bytes | None = None

    def to_dict(self, *, include_content: bool = False) -> dict[str, Any]:
        data = asdict(self)
        if not include_content:
            data.pop("content", None)
        return data


@dataclass
class JobTimings:
    """Timing information normalized from proxy/ComfyUI responses."""

    submitted_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    duration_seconds: float | None = None
    poll_count: int = 0
    last_polled_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class JobResult:
    """Standardized job result returned by the provider layer."""

    job_id: str
    status: str
    outputs: list[OutputFile] = field(default_factory=list)
    error: dict[str, Any] | None = None
    timings: JobTimings = field(default_factory=JobTimings)
    external_status: str | None = None
    raw: dict[str, Any] | None = None

    def to_dict(self, *, include_raw: bool = False) -> dict[str, Any]:
        result = {
            "job_id": self.job_id,
            "status": self.status,
            "outputs": [item.to_dict() for item in self.outputs],
            "error": self.error,
            "timings": self.timings.to_dict(),
        }
        if include_raw:
            result["external_status"] = self.external_status
            result["raw"] = self.raw
        return result


@dataclass
class HealthStatus:
    """Minimal provider connectivity result."""

    healthy: bool
    status: str
    latency_ms: float | None = None
    checked_at: str = field(default_factory=utc_now_iso)
    error: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
