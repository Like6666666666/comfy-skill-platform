"""Static and provider-backed ComfyUI dependency checks."""

from __future__ import annotations

from typing import Any, Protocol

from .models import Skill
from .storage import WorkflowStorage

MODEL_INPUT_FIELDS = {
    "ckpt_name",
    "model_name",
    "unet_name",
    "vae_name",
    "lora_name",
    "clip_name",
    "control_net_name",
    "embedding_name",
    "upscale_model",
}

# Common core nodes only; provider /object_info is authoritative when available.
KNOWN_BUILTIN_NODES = {
    "KSampler",
    "KSamplerAdvanced",
    "CheckpointLoaderSimple",
    "UNETLoader",
    "VAELoader",
    "LoraLoader",
    "CLIPLoader",
    "CLIPTextEncode",
    "EmptyLatentImage",
    "VAEDecode",
    "SaveImage",
    "LoadImage",
    "PreviewImage",
    "ImageScale",
    "ImageBatch",
    "ConditioningCombine",
    "ControlNetLoader",
    "ControlNetApplyAdvanced",
}


class DependencyProvider(Protocol):
    async def list_models(self, server_id: str | None) -> list[str]: ...
    async def list_nodes(self, server_id: str | None) -> list[str]: ...


class MockDependencyProvider:
    def __init__(self, models: list[str] | None = None, nodes: list[str] | None = None) -> None:
        self.models = models or []
        self.nodes = nodes or []

    async def list_models(self, server_id: str | None) -> list[str]:
        return list(self.models)

    async def list_nodes(self, server_id: str | None) -> list[str]:
        return list(self.nodes)


def analyze_workflow(workflow: dict[str, Any]) -> dict[str, list[str]]:
    required_nodes: set[str] = set()
    required_models: set[str] = set()
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        class_type = node.get("class_type")
        if class_type:
            required_nodes.add(str(class_type))
        inputs = node.get("inputs")
        if isinstance(inputs, dict):
            for field in MODEL_INPUT_FIELDS:
                value = inputs.get(field)
                if isinstance(value, str) and value:
                    required_models.add(value)
    custom_nodes = sorted(node for node in required_nodes if node not in KNOWN_BUILTIN_NODES)
    return {
        "required_models": sorted(required_models),
        "required_nodes": sorted(required_nodes),
        "custom_nodes": custom_nodes,
    }


class DependencyService:
    def __init__(self, storage: WorkflowStorage, provider: DependencyProvider | None = None) -> None:
        self.storage = storage
        self.provider = provider

    async def check(self, skill: Skill) -> dict[str, Any]:
        if not skill.workflow_path:
            return {
                "skill_id": skill.id,
                "status": "unknown",
                "required_models": [],
                "required_nodes": [],
                "custom_nodes": [],
                "available_models": [],
                "available_nodes": [],
                "missing_models": [],
                "missing_nodes": [],
                "message": "Skill has no workflow_path",
            }

        workflow = self.storage.read_workflow(skill.workflow_path)
        analysis = analyze_workflow(workflow)
        if self.provider is None:
            return {
                "skill_id": skill.id,
                "status": "unknown",
                **analysis,
                "available_models": [],
                "available_nodes": [],
                "missing_models": [],
                "missing_nodes": [],
                "message": "Dependency provider not configured; static requirements only",
            }

        available_models = await self.provider.list_models(skill.server_id)
        available_nodes = await self.provider.list_nodes(skill.server_id)
        model_set = set(available_models)
        node_set = set(available_nodes)
        missing_models = [item for item in analysis["required_models"] if item not in model_set]
        missing_nodes = [item for item in analysis["required_nodes"] if item not in node_set]
        status = "available" if not missing_models and not missing_nodes else "missing"
        return {
            "skill_id": skill.id,
            "status": status,
            **analysis,
            "available_models": available_models,
            "available_nodes": available_nodes,
            "missing_models": missing_models,
            "missing_nodes": missing_nodes,
            "message": "Dependencies are available" if status == "available" else "Missing dependencies",
        }
