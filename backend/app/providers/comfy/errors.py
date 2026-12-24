"""Typed errors for the ComfyUI provider layer.

Error messages must never include request headers or bearer tokens.
"""

from __future__ import annotations

from typing import Any


class ComfyClientError(Exception):
    """Base class for all ComfyUI provider errors."""

    code = "comfy_client_error"
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
        job_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        self.job_id = job_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "http_status": self.status_code,
            "details": self.details,
            "job_id": self.job_id,
        }


class ConfigurationError(ComfyClientError):
    """Missing or invalid client configuration."""

    code = "configuration_error"


class ComfyConnectionError(ComfyClientError):
    """The proxy or ComfyUI endpoint could not be reached."""

    code = "connection_failed"
    retryable = True


class ComfyAuthenticationError(ComfyClientError):
    """The proxy rejected the bearer token or credentials."""

    code = "authentication_failed"


class ComfyWorkflowValidationError(ComfyClientError):
    """The workflow payload was rejected as invalid."""

    code = "workflow_validation_failed"


class ComfyJobNotFoundError(ComfyClientError):
    """The requested job or asset does not exist."""

    code = "job_not_found"


class ComfyRateLimitError(ComfyClientError):
    """The proxy returned HTTP 429."""

    code = "rate_limited"
    retryable = True


class ComfyServerError(ComfyClientError):
    """The proxy or upstream ComfyUI returned a 5xx response."""

    code = "server_error"
    retryable = True


class ComfyExecutionError(ComfyClientError):
    """The ComfyUI job reached a failed terminal state."""

    code = "execution_failed"


class ComfyTimeoutError(ComfyClientError):
    """Polling did not reach a terminal state before the deadline."""

    code = "job_timeout"

    def __init__(
        self,
        message: str,
        *,
        job_id: str | None = None,
        last_result: Any | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, job_id=job_id, details=details)
        self.last_result = last_result
