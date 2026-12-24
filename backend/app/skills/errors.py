"""Skill layer errors."""

from __future__ import annotations

from typing import Any


class SkillError(Exception):
    code = "skill_error"
    status_code = 400

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code:
            self.code = code

    def to_dict(self, request_id: str | None = None) -> dict[str, Any]:
        body = {"code": self.code, "message": self.message, "details": self.details}
        if request_id:
            body["request_id"] = request_id
        return body


class SkillNotFoundError(SkillError):
    code = "skill_not_found"
    status_code = 404


class SkillValidationError(SkillError):
    code = "skill_validation_failed"
    status_code = 422


class WorkflowStorageError(SkillError):
    code = "workflow_storage_error"
    status_code = 400


class SkillExecutionError(SkillError):
    code = "skill_execution_failed"
    status_code = 502


class SkillTimeoutError(SkillError):
    code = "skill_timeout"
    status_code = 504


class SkillConcurrencyError(SkillError):
    code = "skill_concurrency_limited"
    status_code = 429


class SkillCanceledError(SkillError):
    code = "skill_canceled"
    status_code = 409


class DependencyCheckError(SkillError):
    code = "dependency_check_failed"
    status_code = 502
