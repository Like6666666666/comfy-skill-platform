"""Conversational assistant with OpenAI-compatible tool calling."""

from __future__ import annotations

import copy
import json
import os
import random
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.schemas import AssistantChatRequest, AssistantChatResponse, AssistantOutput, AssistantToolEvent
from app.local_skills.models import LocalSkillPackage
from app.local_skills.service import LocalSkillService
from app.orchestration.auth import Principal
from app.orchestration.errors import NotFoundError, ValidationError
from app.orchestration.models import Server
from app.orchestration.servers import ServerService
from app.providers.comfy.errors import ComfyClientError
from app.providers.comfy.native_client import NativeComfyClient
from app.settings.service import ModelProviderService
from app.tokens.credentials import EnvGatewayCredentialProvider


class AssistantService:
    def __init__(self, session: Session) -> None:
        self.session = session

    async def chat(self, request: AssistantChatRequest, principal: Principal | None = None) -> AssistantChatResponse:
        provider_service = ModelProviderService(self.session)
        provider = provider_service.resolve(request.provider_id)
        skill_service = LocalSkillService(self.session)
        skills = self._load_skills(request.local_skill_ids)
        server = self._resolve_server(request.server_id)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._build_system_prompt(skills, server)},
        ]
        for item in request.history[-20:]:
            if item.role in {"user", "assistant"} and item.content.strip():
                messages.append({"role": item.role, "content": item.content[:12000]})
        messages.append({"role": "user", "content": request.message})

        tool_events: list[AssistantToolEvent] = []
        outputs: list[AssistantOutput] = []
        context = {
            "request": request,
            "skills": skills,
            "server": server,
            "outputs": outputs,
            "events": tool_events,
        }
        tools = self._tool_definitions()
        final_content = ""

        for _ in range(6):
            response = await provider_service.chat_completion(
                provider,
                messages,
                model=request.model,
                temperature=request.temperature,
                tools=tools,
            )
            choice = (response.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            messages.append(message)
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                final_content = str(message.get("content") or "")
                break
            for tool_call in tool_calls:
                await self._execute_tool_call(tool_call, messages, context)

        if not final_content:
            response = await provider_service.chat_completion(
                provider,
                messages,
                model=request.model,
                temperature=request.temperature,
                tools=None,
            )
            final_content = str((response.get("choices") or [{}])[0].get("message", {}).get("content") or "")

        if not final_content:
            final_content = "模型没有返回文本，但工具调用可能已经执行；请查看下方结果。"

        return AssistantChatResponse(
            reply=final_content,
            provider_id=provider.id,
            provider_name=provider.name,
            model=request.model or provider.default_model,
            tool_events=tool_events,
            outputs=outputs,
        )

    def _load_skills(self, skill_ids: list[str]) -> list[LocalSkillPackage]:
        if skill_ids:
            items = list(
                self.session.scalars(
                    select(LocalSkillPackage).where(LocalSkillPackage.id.in_(skill_ids))
                ).all()
            )
            found = {item.id for item in items}
            missing = [skill_id for skill_id in skill_ids if skill_id not in found]
            if missing:
                raise NotFoundError(f"本地 Skill 不存在：{', '.join(missing)}")
            return [item for item in items if item.enabled]
        return list(
            self.session.scalars(
                select(LocalSkillPackage)
                .where(LocalSkillPackage.enabled.is_(True))
                .order_by(LocalSkillPackage.created_at.desc())
                .limit(20)
            ).all()
        )

    def _resolve_server(self, server_id: str | None) -> Server | None:
        if server_id:
            server = ServerService(self.session).get(server_id)
            if not server.enabled:
                raise ValidationError(f"ComfyUI 服务器已停用：{server.name}")
            return server
        return self.session.scalar(
            select(Server).where(Server.enabled.is_(True)).order_by(Server.created_at.desc()).limit(1)
        )

    @staticmethod
    def _build_system_prompt(skills: list[LocalSkillPackage], server: Server | None) -> str:
        skill_lines = [
            f"- {item.id} | {item.name} | {item.description[:160]} | workflow={'yes' if item.workflow_json else 'no'}"
            for item in skills
        ] or ["- 暂无已启用的本地 Skill；用户可在“本地 Skill”页导入 zip/json/md 工作流包。"]
        server_line = "未配置服务器；可在“服务器”页添加原生 ComfyUI 8188 地址。"
        if server:
            mode = (server.metadata_json or {}).get("provider_type", "proxy")
            server_line = f"{server.name} | {server.base_url} | mode={mode}"
        return f"""你是 ComfySkill 桌面软件中的 AI 助手。你可以：
1. 读取用户导入的本地 Skill 包（不是在线市场）。
2. 通过工具调用本机或内网原生 ComfyUI（默认 http://127.0.0.1:8188）生成图片/视频。
3. 调用工具前先判断是否需要 read_local_skill；生成图像/视频必须使用 comfy_generate，不能只口头声称已生成。
4. 如果缺少工作流、服务器或模型配置，明确告诉用户去对应设置页完成，不要编造生成结果。
5. 回复使用简体中文，简洁说明已执行的工具、结果和下一步。

当前可用本地 Skill：
{chr(10).join(skill_lines)}

当前 ComfyUI 服务器：{server_line}
"""

    @staticmethod
    def _tool_definitions() -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "list_local_skills",
                    "description": "列出当前软件中已导入并启用的本地 Skill 包。",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_local_skill",
                    "description": "读取指定本地 Skill 的说明、参数和 ComfyUI 工作流摘要。",
                    "parameters": {
                        "type": "object",
                        "properties": {"skill_id": {"type": "string", "description": "本地 Skill ID"}},
                        "required": ["skill_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_comfy_servers",
                    "description": "列出已配置的 ComfyUI 服务器及其连接模式。",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "comfy_server_health",
                    "description": "检查原生 ComfyUI 8188 服务器是否可连接。",
                    "parameters": {
                        "type": "object",
                        "properties": {"server_id": {"type": "string"}},
                        "required": [],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "comfy_generate",
                    "description": "使用本地 Skill 中的 ComfyUI API 工作流提交生成任务，等待完成并保存输出文件。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "skill_id": {"type": "string"},
                            "server_id": {"type": "string"},
                            "prompt": {"type": "string"},
                            "negative_prompt": {"type": "string"},
                            "seed": {"type": "integer"},
                            "width": {"type": "integer"},
                            "height": {"type": "integer"},
                            "timeout": {"type": "number"},
                        },
                        "required": ["prompt"],
                    },
                },
            },
        ]

    async def _execute_tool_call(
        self,
        tool_call: dict[str, Any],
        messages: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> None:
        function = tool_call.get("function") or {}
        name = str(function.get("name") or tool_call.get("name") or "unknown")
        call_id = str(tool_call.get("id") or f"call_{uuid.uuid4().hex}")
        raw_arguments = function.get("arguments") or "{}"
        try:
            arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else dict(raw_arguments)
        except json.JSONDecodeError:
            arguments = {}
        status = "success"
        summary = ""
        try:
            result = await self._call_tool(name, arguments, context)
            summary = str(result.get("_summary") or f"{name} 执行完成")
        except Exception as exc:  # Tool errors are returned to the model as tool messages.
            status = "error"
            summary = str(exc)[:300]
            result = {"ok": False, "error": str(exc)}
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": name,
                "content": json.dumps(result, ensure_ascii=False, default=str)[:16000],
            }
        )
        context["events"].append(AssistantToolEvent(name=name, status=status, summary=summary, details=result if isinstance(result, dict) else {}))

    async def _call_tool(self, name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        if name == "list_local_skills":
            return {
                "ok": True,
                "skills": [
                    {
                        "id": item.id,
                        "name": item.name,
                        "description": item.description,
                        "has_workflow": bool(item.workflow_json),
                    }
                    for item in context["skills"]
                ],
            }
        if name == "read_local_skill":
            skill_id = str(args.get("skill_id") or "")
            package = next((item for item in context["skills"] if item.id == skill_id), None)
            if package is None:
                package = LocalSkillService(self.session).get(skill_id)
            return {"ok": True, "skill": LocalSkillService(self.session).read_for_ai(package)}
        if name == "list_comfy_servers":
            servers = list(self.session.scalars(select(Server).order_by(Server.created_at.desc())).all())
            return {
                "ok": True,
                "servers": [
                    {
                        "id": item.id,
                        "name": item.name,
                        "base_url": item.base_url,
                        "enabled": item.enabled,
                        "mode": (item.metadata_json or {}).get("provider_type", "proxy"),
                        "status": item.status,
                    }
                    for item in servers
                ],
            }
        if name == "comfy_server_health":
            server = self._resolve_server(args.get("server_id")) or context["server"]
            if server is None:
                raise ValidationError("尚未配置 ComfyUI 服务器")
            client = await self._native_client(server)
            try:
                health = await client.health_check()
                return {"ok": health.healthy, "health": health.to_dict()}
            finally:
                await client.aclose()
        if name == "comfy_generate":
            return await self._generate(args, context)
        raise ValidationError(f"未知工具：{name}")

    async def _generate(self, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        skill_id = args.get("skill_id")
        package = next((item for item in context["skills"] if item.id == skill_id), None) if skill_id else None
        if package is None and skill_id:
            package = LocalSkillService(self.session).get(str(skill_id))
        if package is None:
            package = next((item for item in context["skills"] if item.workflow_json), None)
        if package is None or not package.workflow_json:
            raise ValidationError("没有可用的 ComfyUI 工作流 Skill；请先在“本地 Skill”页导入包含 workflow.json 的 Skill 包。")

        server = self._resolve_server(args.get("server_id")) or context["server"]
        if server is None:
            raise ValidationError("尚未配置 ComfyUI 服务器；请在“服务器”页添加原生 8188 地址。")
        if (server.metadata_json or {}).get("provider_type") != "native":
            raise ValidationError("助手第一版仅支持原生 ComfyUI 8188 直连；请把服务器模式设为 native。")

        workflow = copy.deepcopy(package.workflow_json)
        mapping = package.manifest_json.get("parameter_mapping") if isinstance(package.manifest_json, dict) else None
        params = {
            "prompt": args.get("prompt"),
            "negative_prompt": args.get("negative_prompt"),
            "seed": args.get("seed"),
            "width": args.get("width"),
            "height": args.get("height"),
        }
        workflow = inject_workflow(workflow, params, mapping if isinstance(mapping, dict) else None)

        client = await self._native_client(server)
        try:
            submitted = await client.submit_workflow(workflow)
            prompt_id = submitted["prompt_id"]
            history = await client.wait_for_completion(
                prompt_id,
                timeout=float(args.get("timeout") or 300.0),
            )
            files = await client.extract_outputs(history)
            saved_outputs = []
            for output_file in files:
                saved = self._save_output_file(output_file)
                context["outputs"].append(saved)
                saved_outputs.append(saved.model_dump())
            return {
                "ok": True,
                "prompt_id": prompt_id,
                "skill_id": package.id,
                "skill_name": package.name,
                "outputs": saved_outputs,
                "node_count": len(workflow),
                "_summary": f"ComfyUI 已完成，保存 {len(saved_outputs)} 个输出文件",
            }
        except ComfyClientError as exc:
            raise ValidationError(exc.message) from exc
        finally:
            await client.aclose()

    async def _native_client(self, server: Server) -> NativeComfyClient:
        token = None
        if server.credential_ref:
            token = await EnvGatewayCredentialProvider(server.credential_ref).resolve(server.credential_ref)
        return NativeComfyClient(server.base_url, token)

    @staticmethod
    def _save_output_file(output_file) -> AssistantOutput:
        upload_dir = Path(os.getenv("UPLOAD_STORAGE_DIR", "./data/uploads")).expanduser()
        upload_dir.mkdir(parents=True, exist_ok=True)
        asset_id = uuid.uuid4().hex
        stored_filename = f"{asset_id}.bin"
        (upload_dir / stored_filename).write_bytes(output_file.content)
        metadata = {
            "id": asset_id,
            "filename": output_file.filename,
            "stored_filename": stored_filename,
            "content_type": output_file.content_type,
            "size_bytes": output_file.size_bytes,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source": "assistant",
            "comfy_metadata": output_file.metadata,
        }
        (upload_dir / f"{asset_id}.meta.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return AssistantOutput(
            asset_id=asset_id,
            url=f"/api/v1/skills/assets/{asset_id}",
            filename=output_file.filename,
            content_type=output_file.content_type,
            size_bytes=output_file.size_bytes,
        )


def inject_workflow(
    workflow: dict[str, Any],
    params: dict[str, Any],
    mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Inject prompt/seed/size into a ComfyUI API graph.

    Explicit Skill parameter mapping wins. Without mapping, use common node
    class types and placeholder replacement.
    """
    result = copy.deepcopy(workflow)
    mapping = mapping or {}
    for platform_key, target in mapping.items():
        value = params.get(platform_key)
        if value is None or not isinstance(target, str) or "." not in target:
            continue
        node_id, field = target.split(".", 1)
        if node_id in result and isinstance(result[node_id], dict):
            result[node_id].setdefault("inputs", {})[field] = value

    prompt = params.get("prompt")
    negative = params.get("negative_prompt")
    seed = params.get("seed")
    width = params.get("width")
    height = params.get("height")

    text_nodes = [
        (node_id, node)
        for node_id, node in result.items()
        if isinstance(node, dict) and str(node.get("class_type", "")).lower() in {"cliptextencode", "textencode"}
    ]
    if prompt and text_nodes:
        positive = _choose_text_node(text_nodes, positive=True)
        positive[1].setdefault("inputs", {})["text"] = str(prompt)
        if negative and len(text_nodes) >= 2:
            negative_node = _choose_text_node(text_nodes, positive=False)
            negative_node[1].setdefault("inputs", {})["text"] = str(negative)

    for node in result.values():
        if not isinstance(node, dict):
            continue
        class_type = str(node.get("class_type", "")).lower()
        inputs = node.setdefault("inputs", {})
        if "ksampler" in class_type:
            if seed is not None:
                inputs["seed"] = int(seed)
                if "noise_seed" in inputs:
                    inputs["noise_seed"] = int(seed)
            elif "seed" not in inputs:
                inputs["seed"] = random.randint(0, 2**32 - 1)
        if "emptylatentimage" in class_type or "emptyhunyuanlatentvideo" in class_type:
            if width is not None:
                inputs["width"] = int(width)
            if height is not None:
                inputs["height"] = int(height)

    replacements = {
        "{{prompt}}": str(prompt or ""),
        "{{negative_prompt}}": str(negative or ""),
        "{{seed}}": str(seed if seed is not None else ""),
        "{{width}}": str(width or ""),
        "{{height}}": str(height or ""),
    }
    for node in result.values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if not isinstance(inputs, dict):
            continue
        for key, value in list(inputs.items()):
            if isinstance(value, str):
                for placeholder, replacement in replacements.items():
                    value = value.replace(placeholder, replacement)
                inputs[key] = value
    return result


def _choose_text_node(nodes: list[tuple[str, dict[str, Any]]], *, positive: bool) -> tuple[str, dict[str, Any]]:
    for node_id, node in nodes:
        title = ""
        meta = node.get("_meta")
        if isinstance(meta, dict):
            title = str(meta.get("title") or "")
        text = str(node.get("inputs", {}).get("text") or "")
        haystack = f"{title} {text}".lower()
        if positive and ("positive" in haystack or "正向" in haystack or "prompt" in haystack):
            return node_id, node
        if not positive and ("negative" in haystack or "负向" in haystack):
            return node_id, node
    return nodes[0] if positive else nodes[1]
