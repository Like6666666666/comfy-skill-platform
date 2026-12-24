"""Runtime asset uploads for Skill test invocations.

The initial implementation stores files on the backend filesystem and can
optionally copy them into a local ComfyUI ``input`` directory. It does not
claim to implement a remote ComfyUI proxy upload protocol; remote proxy
forwarding can be added behind the same endpoint once the proxy contract is
confirmed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

router = APIRouter(prefix="/api/v1/skills/assets", tags=["skill-assets"])

_ALLOWED_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".mp4",
    ".webm",
    ".mov",
    ".mkv",
    ".wav",
    ".mp3",
    ".flac",
    ".json",
    ".txt",
}
_ASSET_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_CHUNK_SIZE = 1024 * 1024


def _upload_dir() -> Path:
    path = Path(os.getenv("UPLOAD_STORAGE_DIR", "./data/uploads")).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _max_bytes() -> int:
    try:
        return max(1, int(os.getenv("ASSET_MAX_BYTES", str(50 * 1024 * 1024))))
    except ValueError:
        return 50 * 1024 * 1024


def _safe_filename(filename: str) -> str:
    name = Path(filename or "").name
    name = re.sub(r"[\x00-\x1f/\\:*?\"<>|]", "_", name).strip()
    if not name or name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename")
    if len(name) > 180:
        stem = Path(name).stem[:120]
        suffix = Path(name).suffix[:20]
        name = f"{stem}{suffix}"
    return name


def _meta_path(upload_dir: Path, asset_id: str) -> Path:
    return upload_dir / f"{asset_id}.meta.json"


@router.post("/upload", status_code=201)
async def upload_asset(
    file: UploadFile = File(...),
    copy_to_comfy_input: bool = Form(False),
):
    original_filename = _safe_filename(file.filename or "")
    suffix = Path(original_filename).suffix.lower()
    if suffix not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {suffix or 'unknown'}",
        )

    upload_dir = _upload_dir()
    asset_id = uuid.uuid4().hex
    stored_filename = f"{asset_id}.bin"
    destination = upload_dir / stored_filename
    size_bytes = 0

    try:
        with destination.open("wb") as output:
            while chunk := await file.read(_CHUNK_SIZE):
                size_bytes += len(chunk)
                if size_bytes > _max_bytes():
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum size {_max_bytes()} bytes",
                    )
                output.write(chunk)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except Exception as exc:  # pragma: no cover - filesystem failure path
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Failed to store uploaded file") from exc
    finally:
        await file.close()

    comfy_input_filename: str | None = None
    comfy_input_error: str | None = None
    if copy_to_comfy_input:
        comfy_input_dir = os.getenv("COMFY_INPUT_DIR", "").strip()
        if not comfy_input_dir:
            comfy_input_error = "COMFY_INPUT_DIR is not configured"
        else:
            try:
                input_dir = Path(comfy_input_dir).expanduser()
                input_dir.mkdir(parents=True, exist_ok=True)
                comfy_input_filename = f"{asset_id}_{original_filename}"
                shutil.copy2(destination, input_dir / comfy_input_filename)
            except OSError as exc:
                comfy_input_error = str(exc)
                comfy_input_filename = None

    metadata = {
        "id": asset_id,
        "filename": original_filename,
        "stored_filename": stored_filename,
        "content_type": file.content_type or "application/octet-stream",
        "size_bytes": size_bytes,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "comfy_input_filename": comfy_input_filename,
        "comfy_input_error": comfy_input_error,
    }
    _meta_path(upload_dir, asset_id).write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return metadata


@router.get("/{asset_id}")
async def download_asset(asset_id: str):
    if not _ASSET_ID_RE.fullmatch(asset_id):
        raise HTTPException(status_code=404, detail="Asset not found")

    upload_dir = _upload_dir()
    meta_file = _meta_path(upload_dir, asset_id)
    if not meta_file.is_file():
        raise HTTPException(status_code=404, detail="Asset not found")

    metadata = json.loads(meta_file.read_text(encoding="utf-8"))
    file_path = upload_dir / metadata["stored_filename"]
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Asset file is missing")

    return FileResponse(
        file_path,
        filename=metadata["filename"],
        media_type=metadata.get("content_type", "application/octet-stream"),
    )
