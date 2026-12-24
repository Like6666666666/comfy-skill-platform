"""Import, parse, store and read local Skill packages."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import uuid
import zipfile
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.local_skills.models import LocalSkillPackage
from app.orchestration.errors import NotFoundError, ValidationError

MAX_PACKAGE_BYTES = 100 * 1024 * 1024
MAX_TEXT_BYTES = 300_000
ALLOWED_SUFFIXES = {".zip", ".json", ".md", ".markdown", ".txt", ".yaml", ".yml"}
MANIFEST_NAMES = {"manifest.json", "skill.json", "package.json"}
MARKDOWN_NAMES = {"SKILL.md", "skill.md", "README.md", "readme.md"}
WORKFLOW_NAMES = {"workflow.json", "comfyui-workflow.json", "workflow_api.json", "comfy_workflow.json"}


def get_local_skill_storage_root() -> Path:
    root = Path(
        os.getenv(
            "LOCAL_SKILL_STORAGE_DIR",
            str(Path(os.getenv("UPLOAD_STORAGE_DIR", "data/uploads")) / "local-skills"),
        )
    )
    root.mkdir(parents=True, exist_ok=True)
    return root


class LocalSkillService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self, *, enabled_only: bool = False) -> list[LocalSkillPackage]:
        query = select(LocalSkillPackage).order_by(LocalSkillPackage.created_at.desc())
        if enabled_only:
            query = query.where(LocalSkillPackage.enabled.is_(True))
        return list(self.session.scalars(query).all())

    def get(self, package_id: str) -> LocalSkillPackage:
        package = self.session.get(LocalSkillPackage, package_id)
        if package is None:
            raise NotFoundError(f"Local Skill package not found: {package_id}")
        return package

    def set_enabled(self, package_id: str, enabled: bool) -> LocalSkillPackage:
        package = self.get(package_id)
        package.enabled = enabled
        self.session.commit()
        self.session.refresh(package)
        return package

    def delete(self, package_id: str) -> None:
        package = self.get(package_id)
        storage_dir = Path(package.storage_dir)
        self.session.delete(package)
        self.session.commit()
        if storage_dir.exists() and storage_dir.is_dir():
            shutil.rmtree(storage_dir, ignore_errors=True)

    async def import_package(self, upload: UploadFile, *, enabled: bool = True) -> LocalSkillPackage:
        original_name = Path(upload.filename or "skill-package").name
        suffix = Path(original_name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise ValidationError(f"不支持的 Skill 文件类型：{suffix or '未知'}；支持 zip/json/md/yaml/txt")

        package_id = str(uuid.uuid4())
        package_dir = get_local_skill_storage_root() / package_id
        package_dir.mkdir(parents=True, exist_ok=True)
        source_path = package_dir / f"source{suffix}"
        total = 0
        try:
            with source_path.open("wb") as target:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_PACKAGE_BYTES:
                        raise ValidationError("Skill 包超过 100MB 限制")
                    target.write(chunk)

            if suffix == ".zip":
                self._safe_extract_zip(source_path, package_dir)
            else:
                destination = package_dir / original_name
                destination.write_bytes(source_path.read_bytes())

            parsed = self._parse_package(package_dir, original_name)
            package = LocalSkillPackage(
                id=package_id,
                name=parsed["name"],
                description=parsed["description"],
                version=parsed["version"],
                source_filename=original_name,
                storage_dir=str(package_dir),
                manifest_json=parsed["manifest"],
                skill_markdown=parsed["skill_markdown"],
                workflow_json=parsed["workflow"],
                enabled=enabled,
            )
            self.session.add(package)
            self.session.commit()
            self.session.refresh(package)
            return package
        except Exception:
            shutil.rmtree(package_dir, ignore_errors=True)
            raise

    def read_for_ai(self, package: LocalSkillPackage, *, max_chars: int = 12000) -> dict[str, Any]:
        workflow = package.workflow_json or {}
        return {
            "id": package.id,
            "name": package.name,
            "description": package.description,
            "version": package.version,
            "enabled": package.enabled,
            "skill_markdown": (package.skill_markdown or "")[:max_chars],
            "workflow_summary": summarize_workflow(workflow) if workflow else None,
            "has_workflow": bool(workflow),
        }

    def _safe_extract_zip(self, source_path: Path, destination: Path) -> None:
        destination_resolved = destination.resolve()
        try:
            with zipfile.ZipFile(source_path) as archive:
                for info in archive.infolist():
                    raw_name = info.filename.replace("\\", "/")
                    if raw_name.startswith("/") or ".." in Path(raw_name).parts:
                        raise ValidationError(f"Zip 包含不安全路径：{info.filename}")
                    mode = info.external_attr >> 16
                    if stat.S_ISLNK(mode):
                        raise ValidationError(f"Zip 不允许符号链接：{info.filename}")
                    target = (destination / raw_name).resolve()
                    if destination_resolved not in target.parents and target != destination_resolved:
                        raise ValidationError(f"Zip 路径越界：{info.filename}")
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info) as source, target.open("wb") as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
        except zipfile.BadZipFile as exc:
            raise ValidationError("无法解析 Zip Skill 包") from exc

    def _parse_package(self, package_dir: Path, fallback_name: str) -> dict[str, Any]:
        manifest: dict[str, Any] = {}
        manifest_path = self._find_first(package_dir, MANIFEST_NAMES)
        if manifest_path and manifest_path.suffix.lower() == ".json":
            manifest = self._load_json(manifest_path) or {}

        markdown_path = self._find_first(package_dir, MARKDOWN_NAMES)
        markdown = self._read_text(markdown_path) if markdown_path else ""

        workflow = None
        explicit_workflow = self._find_first(package_dir, WORKFLOW_NAMES)
        if explicit_workflow and explicit_workflow.suffix.lower() == ".json":
            workflow = self._load_json(explicit_workflow)
        if not is_comfy_workflow(workflow):
            workflow = self._find_comfy_workflow(package_dir, manifest_path)
        if not is_comfy_workflow(workflow) and isinstance(manifest.get("workflow"), dict):
            workflow = manifest["workflow"]

        name = str(manifest.get("name") or "").strip()
        if not name and markdown:
            match = re.search(r"^#\s+(.+?)\s*$", markdown, re.MULTILINE)
            if match:
                name = match.group(1).strip()
        if not name:
            name = Path(fallback_name).stem

        description = str(manifest.get("description") or "").strip()
        if not description and markdown:
            description = self._first_paragraph(markdown)
        if not description and workflow:
            description = summarize_workflow(workflow) or "ComfyUI 工作流 Skill"

        version = str(manifest.get("version") or "0.1.0")
        skill_markdown = markdown
        if not skill_markdown:
            skill_markdown = self._build_markdown(name, description, manifest, workflow)

        return {
            "name": name[:200],
            "description": description[:1000],
            "version": version[:50],
            "manifest": manifest,
            "skill_markdown": skill_markdown,
            "workflow": workflow if is_comfy_workflow(workflow) else None,
        }

    @staticmethod
    def _find_first(root: Path, names: set[str]) -> Path | None:
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.name in names:
                return path
        return None

    @staticmethod
    def _find_comfy_workflow(root: Path, skip: Path | None) -> dict[str, Any] | None:
        for path in sorted(root.rglob("*.json")):
            if skip and path.resolve() == skip.resolve():
                continue
            data = LocalSkillService._load_json(path)
            if is_comfy_workflow(data):
                return data
        return None

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any] | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _read_text(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT_BYTES]
        except OSError:
            return ""

    @staticmethod
    def _first_paragraph(markdown: str) -> str:
        for block in re.split(r"\n\s*\n", markdown):
            text = re.sub(r"^#+\s*", "", block).strip()
            text = re.sub(r"[*`>]", "", text)
            if text and not text.startswith(("!", "[")):
                return text[:500]
        return ""

    @staticmethod
    def _build_markdown(name: str, description: str, manifest: dict[str, Any], workflow: dict[str, Any] | None) -> str:
        lines = [f"# {name}", "", description or "本地导入的 ComfyUI Skill。", ""]
        if manifest:
            lines.extend(["## Manifest", "```json", json.dumps(manifest, ensure_ascii=False, indent=2)[:8000], "```", ""])
        if workflow:
            summary = summarize_workflow(workflow)
            lines.extend(["## ComfyUI Workflow", summary or "已包含 ComfyUI API 工作流。", ""])
        return "\n".join(lines)

    @staticmethod
    def _is_under(path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except ValueError:
            return False


def is_comfy_workflow(data: Any) -> bool:
    if not isinstance(data, dict) or not data:
        return False
    return any(isinstance(node, dict) and "class_type" in node for node in data.values())


def summarize_workflow(workflow: dict[str, Any]) -> str:
    if not is_comfy_workflow(workflow):
        return ""
    counts: dict[str, int] = {}
    titles: list[str] = []
    for node_id, node in workflow.items():
        if not isinstance(node, dict):
            continue
        class_type = str(node.get("class_type") or "Unknown")
        counts[class_type] = counts.get(class_type, 0) + 1
        title = node.get("_meta", {}).get("title") if isinstance(node.get("_meta"), dict) else None
        titles.append(f"{node_id}:{title or class_type}")
    top = ", ".join(f"{name}×{count}" for name, count in sorted(counts.items())[:12])
    return f"节点 {len(workflow)} 个；类型：{top}。"
