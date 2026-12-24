"""Controlled workflow JSON storage.

The local directory implementation is the MVP object-storage replacement.
All caller-supplied paths are resolved under the configured root and rejected
if they escape it.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from .errors import WorkflowStorageError

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class WorkflowStorage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve_relative(self, relative_path: str) -> Path:
        if not relative_path or not isinstance(relative_path, str):
            raise WorkflowStorageError("workflow_path is required")
        candidate = Path(relative_path)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise WorkflowStorageError("workflow_path must be a safe relative path")
        root = self.root.resolve()
        target = (root / candidate).resolve()
        if not target.is_relative_to(root):
            raise WorkflowStorageError("workflow_path escapes the controlled storage directory")
        return target

    def save_workflow(self, skill_id: str, workflow: dict[str, Any]) -> str:
        if not _SAFE_ID_RE.fullmatch(skill_id):
            raise WorkflowStorageError("invalid skill_id for workflow storage")
        if not isinstance(workflow, dict) or not workflow:
            raise WorkflowStorageError("workflow must be a non-empty JSON object")

        relative = f"{skill_id}/{uuid.uuid4().hex}.json"
        target = self.resolve_relative(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(workflow, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return relative.replace("\\", "/")

    def read_workflow(self, relative_path: str) -> dict[str, Any]:
        target = self.resolve_relative(relative_path)
        if not target.is_file():
            raise WorkflowStorageError(f"workflow file not found: {relative_path}")
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise WorkflowStorageError("workflow JSON is invalid") from exc
        if not isinstance(data, dict):
            raise WorkflowStorageError("workflow JSON must be an object")
        return data

    def delete_workflow(self, relative_path: str) -> None:
        target = self.resolve_relative(relative_path)
        if target.is_file():
            target.unlink()
