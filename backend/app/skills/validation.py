"""JSON Schema validation and audit argument sanitization."""

from __future__ import annotations

import copy
import re
from typing import Any

from jsonschema import Draft202012Validator

from .errors import SkillValidationError

_SENSITIVE_KEY_RE = re.compile(r"(token|api[_-]?key|secret|password|authorization|cookie)", re.IGNORECASE)
_MAX_STRING_LENGTH = 200
_MAX_LIST_ITEMS = 20
_MAX_DICT_KEYS = 50
_MAX_DEPTH = 3


def validate_args(
    args_schema: dict[str, Any],
    args: dict[str, Any],
    defaults: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(args_schema, dict):
        raise SkillValidationError("args_schema must be a JSON Schema object")
    if not isinstance(args, dict):
        raise SkillValidationError("args must be an object")

    schema = copy.deepcopy(args_schema)
    schema.setdefault("type", "object")
    # Skill parameters are a whitelist by default.
    schema.setdefault("additionalProperties", False)

    merged = {**(defaults or {}), **args}
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(merged), key=lambda err: list(err.absolute_path))
    if errors:
        first = errors[0]
        path = ".".join(str(part) for part in first.absolute_path) or "root"
        raise SkillValidationError(
            f"Invalid skill arguments at {path}: {first.message}",
            details={
                "path": path,
                "errors": [
                    {
                        "path": ".".join(str(part) for part in err.absolute_path),
                        "message": err.message,
                    }
                    for err in errors[:10]
                ],
            },
        )
    return merged


def validate_defaults(args_schema: dict[str, Any], defaults: dict[str, Any]) -> None:
    """Validate default values without requiring call-time-only fields."""
    schema = copy.deepcopy(args_schema)
    schema.pop("required", None)
    validate_args(schema, {}, defaults)


def sanitize_args_for_audit(value: Any, *, depth: int = 0) -> Any:
    """Return a JSON-safe, truncated and redacted copy for audit logs."""
    if depth >= _MAX_DEPTH:
        return "<max-depth>"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= _MAX_DICT_KEYS:
                result["<truncated_keys>"] = True
                break
            if _SENSITIVE_KEY_RE.search(str(key)):
                result[key] = "<redacted>"
            else:
                result[key] = sanitize_args_for_audit(item, depth=depth + 1)
        return result
    if isinstance(value, list):
        return [
            sanitize_args_for_audit(item, depth=depth + 1)
            for item in value[:_MAX_LIST_ITEMS]
        ] + ([{"<truncated_items>": len(value) - _MAX_LIST_ITEMS}] if len(value) > _MAX_LIST_ITEMS else [])
    if isinstance(value, str):
        if _SENSITIVE_KEY_RE.search(value):
            return "<redacted>"
        return value[:_MAX_STRING_LENGTH] + ("..." if len(value) > _MAX_STRING_LENGTH else "")
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:_MAX_STRING_LENGTH]
