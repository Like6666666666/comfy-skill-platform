"""Safe adapter for comfyui-skill-cli.

The CLI is always invoked through an argv array. Never use shell=True and never
interpolate user input into a command string.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .errors import SkillValidationError

CLI_SKILL_ID_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
CLI_SERVER_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def validate_cli_skill_id(skill_id: str) -> str:
    normalized = str(skill_id or "").strip()
    if not normalized or ".." in normalized.split("/") or normalized.startswith("-"):
        raise SkillValidationError("invalid CLI skill id")
    if not CLI_SKILL_ID_RE.fullmatch(normalized):
        raise SkillValidationError("CLI skill id contains unsupported characters")
    return normalized


def validate_cli_server_id(server_id: str | None) -> str | None:
    if server_id is None or server_id == "":
        return None
    normalized = str(server_id).strip()
    if not CLI_SERVER_ID_RE.fullmatch(normalized):
        raise SkillValidationError("invalid CLI server id")
    return normalized


def build_cli_argv(
    command: str,
    skill_id: str,
    args: dict[str, Any],
    *,
    server_id: str | None = None,
) -> list[str]:
    """Build an argv list for ``comfyui-skill run``.

    ``args`` is serialized as one JSON argument, not concatenated into shell text.
    """
    safe_skill_id = validate_cli_skill_id(skill_id)
    safe_server_id = validate_cli_server_id(server_id)
    if not isinstance(args, dict):
        raise SkillValidationError("CLI args must be an object")

    argv = [
        command,
        "run",
        safe_skill_id,
        "--args",
        json.dumps(args, ensure_ascii=False, separators=(",", ":")),
        "--json",
    ]
    if safe_server_id:
        argv.extend(["--server", safe_server_id])
    return argv
