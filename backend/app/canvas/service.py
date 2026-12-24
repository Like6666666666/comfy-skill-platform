"""One-sentence canvas generation: LLM prompt optimization + native ComfyUI."""

from __future__ import annotations

import json
import os
import random
import re
import struct
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.service import inject_workflow
from app.canvas.schemas import CanvasGenerateRequest, CanvasGenerateResponse, CanvasOutput
from app.local_skills.models import LocalSkillPackage
from app.orchestration.errors import NotFoundError, ValidationError
from app.orchestration.models import Server
from app.orchestration.servers import ServerService
from app.providers.comfy.errors import ComfyClientError
from app.providers.comfy.native_client import NativeComfyClient
from app.settings.service import ModelProviderService
from app.tokens.credentials import EnvGatewayCredentialProvider




def _image_media_type(filename: str, fallback: str = "application/octet-stream") -> str:
    suffix = Path(filename).suffix.lower()
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
    }.get(suffix, fallback)


def _png_dimensions(content: bytes) -> tuple[int | None, int | None]:
    if len(content) >= 24 and content[:8] == b"\x89PNG\r\n\x1a\n":
        width, height = struct.unpack(">II", content[16:24])
        return int(width), int(height)
    return None, None


def build_default_txt2img_workflow(
    *,
    checkpoint: str,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    steps: int,
    cfg: float,
    seed: int,
) -> dict[str, Any]:
    """Build the standard ComfyUI API graph for text-to-image."""
    return {
        "4": {
            "class_type": "CheckpointLoaderSimple",
            "_meta": {"title": "Checkpoint"},
            "inputs": {"ckpt_name": checkpoint},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "_meta": {"title": "Positive Prompt"},
            "inputs": {"text": prompt, "clip": ["4", 1]},
        },
        "7": {
            "class_type": "CLIPTextEncode",
            "_meta": {"title": "Negative Prompt"},
            "inputs": {"text": negative_prompt, "clip": ["4", 1]},
        },
        "5": {
            "class_type": "EmptyLatentImage",
            "_meta": {"title": "Latent Size"},
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "3": {
            "class_type": "KSampler",
            "_meta": {"title": "Sampler"},
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1,
                "model": ["4", 0],
                "positive": ["6", 0],
                "negative": ["7", 0],
                "latent_image": ["5", 0],
            },
        },
        "8": {
            "class_type": "VAEDecode",
            "_meta": {"title": "VAE Decode"},
            "inputs": {"samples": ["3", 0], "vae": ["4", 2]},
        },
        "9": {
            "class_type": "SaveImage",
            "_meta": {"title": "Save Image"},
            "inputs": {"filename_prefix": "ComfySkillCanvas", "images": ["8", 0]},
        },
    }


class CanvasService:
    def __init__(self, session: Session) -> None:
        self.session = session

    async def generate(self, payload: CanvasGenerateRequest) -> CanvasGenerateResponse:
        started = time.perf_counter()
        request_id = uuid.uuid4().hex
        original_prompt = payload.prompt
        optimized_by_model = False
        server = self._resolve_native_server(payload.server_id)
        provider_service = ModelProviderService(self.session)
        provider = None
        enhance_note: str | None = None

        if payload.optimize_prompt:
            try:
                provider = provider_service.resolve(payload.provider_id)
            except ValidationError as exc:
                enhance_note = f"未调用模型：{exc.message}"
            if provider is not None:
                try:
                    optimized, negative, note = await self._optimize_prompt(
                        provider_service,
                        provider,
                        payload,
                    )
                except Exception as exc:  # model failure should not block direct generation
                    enhance_note = f"模型优化失败，已直接使用原始提示词：{str(exc)[:240]}"
                else:
                    if optimized:
                        payload = payload.model_copy(
                            update={"prompt": optimized, "negative_prompt": negative}
                        )
                        optimized_by_model = True
                    enhance_note = note
        else:
            enhance_note = "已关闭模型优化，直接使用原始提示词"

        seed = payload.seed if payload.seed is not None else random.randint(1, 2**31 - 1)
        client = await self._native_client(server)
        skill: LocalSkillPackage | None = None
        checkpoint: str | None = None
        workflow_source = "auto_txt2img"
        try:
            if payload.skill_id:
                skill = self.session.get(LocalSkillPackage, payload.skill_id)
                if skill is None:
                    raise NotFoundError(f"本地 Skill 不存在：{payload.skill_id}")
                if not skill.workflow_json:
                    raise ValidationError(f"本地 Skill「{skill.name}」没有可用的 ComfyUI 工作流")
                mapping = (skill.manifest_json or {}).get("parameter_mapping")
                workflow = inject_workflow(
                    skill.workflow_json,
                    {
                        "prompt": payload.prompt,
                        "negative_prompt": payload.negative_prompt,
                        "seed": seed,
                        "width": payload.width,
                        "height": payload.height,
                    },
                    mapping if isinstance(mapping, dict) else None,
                )
                workflow_source = "local_skill"
            else:
                checkpoint = await self._pick_checkpoint(client)
                workflow = build_default_txt2img_workflow(
                    checkpoint=checkpoint,
                    prompt=payload.prompt,
                    negative_prompt=payload.negative_prompt,
                    width=payload.width,
                    height=payload.height,
                    steps=payload.steps,
                    cfg=payload.cfg,
                    seed=seed,
                )

            source_for_ai = payload.prompt + "\n" + payload.negative_prompt
            prompt_summary = {
                "prompt": source_for_ai[:400],
                "nodes": [
                    {
                        "id": node_id,
                        "class_type": str(node.get("class_type", ""))
                        if isinstance(node, dict)
                        else "",
                    }
                    for node_id, node in workflow.items()
                ][:20],
                "node_count": len(workflow),
            }

            submitted = await client.submit_workflow(workflow)
            prompt_id = str(submitted["prompt_id"])
            history = await client.wait_for_completion(prompt_id, timeout=payload.timeout)
            files = await client.extract_outputs(history)
            outputs: list[CanvasOutput] = []
            for output_file in files:
                saved = self._save_output_file(output_file)
                width, height = _png_dimensions(output_file.content or b"")
                outputs.append(saved.model_copy(update={"width": width, "height": height}))

            if not outputs:
                raise ValidationError(
                    "ComfyUI 执行完成，但没有返回图片/视频输出。请确认工作流包含 SaveImage 或视频输出节点。"
                )

            elapsed = round(time.perf_counter() - started, 2)
            return CanvasGenerateResponse(
                request_id=request_id,
                original_prompt=original_prompt,
                final_prompt=payload.prompt,
                negative_prompt=payload.negative_prompt,
                provider_id=provider.id if provider else None,
                provider_name=provider.name if provider else None,
                model=payload.model or (provider.default_model if provider else None),
                optimized_by_model=optimized_by_model,
                enhance_note=enhance_note,
                server_id=server.id,
                server_name=server.name,
                skill_id=skill.id if skill else None,
                skill_name=skill.name if skill else None,
                workflow_source=workflow_source,
                checkpoint=checkpoint,
                seed=seed,
                width=payload.width,
                height=payload.height,
                elapsed_seconds=elapsed,
                outputs=outputs,
                workflow_preview=prompt_summary,
            )
        except ComfyClientError as exc:
            raise ValidationError(exc.message) from exc
        finally:
            await client.aclose()

    async def _optimize_prompt(
        self,
        provider_service: ModelProviderService,
        provider,
        payload: CanvasGenerateRequest,
    ) -> tuple[str, str, str]:
        system_prompt = (
            "你是 ComfyUI 的提示词优化助手。请把用户的一句话改写成适合文生图/视频模型的高质量提示词："
            "保留用户主体意图，补充风格、材质、光线、构图与画质细节。默认输出英文提示词，"
            "negative_prompt 填写需要避免的元素。只返回 JSON，格式为 "
            '{"prompt": "...", "negative_prompt": "..."}，不要 Markdown 代码块。'
        )
        user_content = payload.prompt
        if payload.negative_prompt:
            user_content += f"\n用户指定的负面提示词：{payload.negative_prompt}"
        response = await provider_service.chat_completion(
            provider,
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            model=payload.model,
            temperature=0.5,
        )
        content = str((((response.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
        if not content:
            return "", payload.negative_prompt, "模型返回为空，已使用原始提示词"
        parsed = self._parse_json_object(content)
        if parsed and isinstance(parsed.get("prompt"), str) and parsed["prompt"].strip():
            neg = parsed.get("negative_prompt")
            if payload.negative_prompt:
                neg = payload.negative_prompt
            return (
                parsed["prompt"].strip(),
                str(neg or "").strip(),
                "提示词已由模型优化",
            )
        cleaned = re.sub(r"^```[a-zA-Z]*\n?|```$", "", content).strip()
        return cleaned[:2000], payload.negative_prompt, "模型返回非 JSON，已按纯文本提示词使用"

    @staticmethod
    def _parse_json_object(content: str) -> dict[str, Any] | None:
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE)
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", content, flags=re.DOTALL)
            if not match:
                return None
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
            return data if isinstance(data, dict) else None

    def _resolve_native_server(self, server_id: str | None) -> Server:
        if server_id:
            server = ServerService(self.session).get(server_id)
            if not server.enabled:
                raise ValidationError(f"ComfyUI 服务器已停用：{server.name}")
            if (server.metadata_json or {}).get("provider_type") != "native":
                raise ValidationError(
                    f"服务器「{server.name}」不是 native 模式。画布需要原生 ComfyUI 8188 直连，请在 Servers 页把连接模式改为 native。",
                    code="setup_required",
                )
            return server

        enabled = list(
            self.session.scalars(
                select(Server).where(Server.enabled.is_(True)).order_by(Server.created_at.desc())
            ).all()
        )
        for server in enabled:
            if (server.metadata_json or {}).get("provider_type") == "native":
                return server
        if enabled:
            raise ValidationError(
                f"服务器「{enabled[0].name}」不是 native 模式。画布需要原生 ComfyUI 8188 直连，请在 Servers 页把连接模式改为 native。",
                code="setup_required",
            )
        raise ValidationError(
            "还没有连接 ComfyUI。请先点击画布上的“一键连接本机 ComfyUI 8188”，或在 Servers 页添加服务器。",
            code="setup_required",
        )

    async def _pick_checkpoint(self, client: NativeComfyClient) -> str:
        try:
            checkpoints = await client.list_checkpoints()
        except Exception as exc:
            raise ValidationError(f"无法读取 ComfyUI 模型列表：{exc}") from exc
        if not checkpoints:
            raise ValidationError(
                "ComfyUI 中没有找到 Checkpoint 模型。请把模型放到 models/checkpoints 并重启 ComfyUI，或在“本地 Skill”页导入带工作流的 Skill。"
            )
        return checkpoints[0]

    async def _native_client(self, server: Server) -> NativeComfyClient:
        token = None
        if server.credential_ref:
            token = await EnvGatewayCredentialProvider(server.credential_ref).resolve(server.credential_ref)
        return NativeComfyClient(server.base_url, token)

    @staticmethod
    def _save_output_file(output_file) -> CanvasOutput:
        upload_dir = Path(os.getenv("UPLOAD_STORAGE_DIR", "./data/uploads")).expanduser()
        upload_dir.mkdir(parents=True, exist_ok=True)
        asset_id = uuid.uuid4().hex
        stored_filename = f"{asset_id}.bin"
        content = output_file.content or b""
        (upload_dir / stored_filename).write_bytes(content)
        content_type = _image_media_type(output_file.filename or "", output_file.content_type or "application/octet-stream")
        metadata = {
            "id": asset_id,
            "filename": output_file.filename,
            "stored_filename": stored_filename,
            "content_type": content_type,
            "size_bytes": len(content),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source": "canvas",
            "comfy_metadata": output_file.metadata,
        }
        (upload_dir / f"{asset_id}.meta.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return CanvasOutput(
            asset_id=asset_id,
            url=f"/api/v1/skills/assets/{asset_id}",
            filename=output_file.filename or f"{asset_id}.png",
            content_type=content_type,
            size_bytes=len(content),
        )