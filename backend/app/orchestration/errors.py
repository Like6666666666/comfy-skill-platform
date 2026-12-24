"""Unified orchestration errors."""

from __future__ import annotations

from typing import Any


class OrchestrationError(Exception):
    code = "orchestration_error"
    status_code = 500

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code:
            self.code = code
        if status_code is not None:
            self.status_code = status_code

    def to_dict(self, request_id: str | None = None) -> dict[str, Any]:
        body = {"code": self.code, "message": self.message, "details": self.details}
        if request_id:
            body["request_id"] = request_id
        return body


class AuthenticationError(OrchestrationError):
    code = "authentication_failed"
    status_code = 401


class AuthorizationError(OrchestrationError):
    code = "forbidden"
    status_code = 403


class NotFoundError(OrchestrationError):
    code = "not_found"
    status_code = 404


class ConflictError(OrchestrationError):
    code = "conflict"
    status_code = 409


class RateLimitError(OrchestrationError):
    code = "rate_limited"
    status_code = 429


class ValidationError(OrchestrationError):
    code = "validation_failed"
    status_code = 422
