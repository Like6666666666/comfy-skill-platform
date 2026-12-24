"""Tests for the one-sentence canvas generation service."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.canvas.schemas import CanvasGenerateRequest
from app.canvas.service import CanvasService, build_default_txt2img_workflow
from app.db import Base
from app.local_skills.models import LocalSkillPackage
from app.orchestration.errors import ValidationError
from app.orchestration.models import Server  # noqa: F401
from app.orchestration.schemas import ServerCreate
from app.orchestration.servers import ServerService
from app.providers.comfy.native_client import NativeComfyClient
from app.settings.models import ModelProvider  # noqa: F401
from app.settings.schemas import ProviderCreate
from app.settings.service import ModelProviderService

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)


class FakeComfyUI:
    def __init__(self, checkpoints: list[str] | None = None) -> None:
        self.checkpoints = checkpoints if checkpoints is not None else ["dream.safetensors"]
        self.submitted: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/object_info":
            return httpx.Response(
                200,
                json={
                    "CheckpointLoaderSimple": {
                        "input": {"required": {"ckpt_name": [self.checkpoints]}}
                    }
                },
            )
        if path == "/prompt":
            payload = json.loads(request.content.decode("utf-8"))
            self.submitted.append(payload)
            return httpx.Response(200, json={"prompt_id": "prompt-1", "number": 1, "node_errors": {}})
        if path == "/history/prompt-1":
            return httpx.Response(
                200,
                json={
                    "prompt-1": {
                        "status": {"status_str": "success", "completed": True},
                        "outputs": {
                            "9": {
                                "images": [
                                    {"filename": "canvas_out.png", "subfolder": "", "type": "output"}
                                ]
                            }
                        },
                    }
                },
            )
        if path == "/view":
            return httpx.Response(200, content=PNG_1X1, headers={"content-type": "image/png"})
        return httpx.Response(404, json={"error": "not found"})


class CanvasServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        self.session = sessionmaker(bind=engine, expire_on_commit=False)()
        self.server_service = ServerService(self.session)
        self.provider_service = ModelProviderService(self.session)
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"UPLOAD_STORAGE_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def _create_server(self) -> Server:
        return self.server_service.create(
            ServerCreate(
                name="本机 ComfyUI 8188",
                base_url="http://127.0.0.1:8188",
                enabled=True,
                metadata={"provider_type": "native"},
            )
        )

    def _create_provider(self) -> str:
        provider = self.provider_service.create(
            ProviderCreate(
                name="DeepSeek",
                vendor="deepseek",
                mode="direct",
                base_url="https://api.deepseek.com/v1",
                api_key="sk-test-123456",
                default_model="deepseek-chat",
                is_default=True,
            )
        )
        return provider.id

    async def _run_generate(self, payload: CanvasGenerateRequest, fake: FakeComfyUI):
        transport = httpx.MockTransport(fake.handler)

        async def fake_native_client(_server: Server) -> NativeComfyClient:
            return NativeComfyClient(_server.base_url, transport=transport)

        with patch.object(CanvasService, "_native_client", new=AsyncMock(side_effect=fake_native_client)):
            return await CanvasService(self.session).generate(payload)

    async def test_generate_auto_txt2img_with_model_optimization(self) -> None:
        self._create_server()
        provider_id = self._create_provider()
        fake = FakeComfyUI(["dream.safetensors", "other.ckpt"])

        with patch.object(
            CanvasService,
            "_optimize_prompt",
            new=AsyncMock(
                return_value=(
                    "a cinematic orange cat astronaut, pixar style, studio lighting",
                    "blurry, low quality",
                    "提示词已由模型优化",
                )
            ),
        ):
            response = await self._run_generate(
                CanvasGenerateRequest(
                    prompt="一只宇航员橘猫",
                    provider_id=provider_id,
                    width=768,
                    height=512,
                    steps=20,
                    cfg=6.5,
                    seed=42,
                    optimize_prompt=True,
                ),
                fake,
            )

        self.assertTrue(response.optimized_by_model)
        self.assertEqual(response.original_prompt, "一只宇航员橘猫")
        self.assertEqual(response.final_prompt, "a cinematic orange cat astronaut, pixar style, studio lighting")
        self.assertEqual(response.negative_prompt, "blurry, low quality")
        self.assertEqual(response.workflow_source, "auto_txt2img")
        self.assertEqual(response.checkpoint, "dream.safetensors")
        self.assertEqual(response.seed, 42)
        self.assertEqual(response.width, 768)
        self.assertEqual(response.height, 512)
        self.assertEqual(len(response.outputs), 1)
        output = response.outputs[0]
        self.assertEqual(output.url, f"/api/v1/skills/assets/{output.asset_id}")
        self.assertEqual(output.width, 1)
        self.assertEqual(output.height, 1)
        saved = Path(self.tmp.name) / f"{output.asset_id}.bin"
        self.assertTrue(saved.exists())
        self.assertEqual(saved.read_bytes(), PNG_1X1)

        self.assertEqual(len(fake.submitted), 1)
        workflow = fake.submitted[0]["prompt"]
        self.assertEqual(workflow["4"]["inputs"]["ckpt_name"], "dream.safetensors")
        self.assertEqual(workflow["6"]["inputs"]["text"], response.final_prompt)
        self.assertEqual(workflow["7"]["inputs"]["text"], "blurry, low quality")
        self.assertEqual(workflow["5"]["inputs"]["width"], 768)
        self.assertEqual(workflow["5"]["inputs"]["height"], 512)
        self.assertEqual(workflow["3"]["inputs"]["steps"], 20)
        self.assertEqual(workflow["3"]["inputs"]["cfg"], 6.5)
        self.assertEqual(workflow["3"]["inputs"]["seed"], 42)

    async def test_model_optimization_failure_falls_back_to_original_prompt(self) -> None:
        self._create_server()
        provider_id = self._create_provider()
        fake = FakeComfyUI()

        with patch.object(
            CanvasService,
            "_optimize_prompt",
            new=AsyncMock(side_effect=RuntimeError("upstream 502")),
        ):
            response = await self._run_generate(
                CanvasGenerateRequest(prompt="雨夜霓虹街道", provider_id=provider_id, optimize_prompt=True),
                fake,
            )

        self.assertFalse(response.optimized_by_model)
        self.assertEqual(response.final_prompt, "雨夜霓虹街道")
        self.assertIn("模型优化失败", response.enhance_note or "")
        self.assertEqual(len(response.outputs), 1)

    async def test_generate_local_skill_workflow(self) -> None:
        self._create_server()
        skill = LocalSkillPackage(
            name="文生图演示 Skill",
            description="demo",
            version="1.0.0",
            manifest_json={
                "parameter_mapping": {
                    "prompt": "6.text",
                    "negative_prompt": "7.text",
                    "seed": "3.seed",
                    "width": "5.width",
                    "height": "5.height",
                }
            },
            skill_markdown="# demo",
            workflow_json=build_default_txt2img_workflow(
                checkpoint="skill_model.safetensors",
                prompt="{{prompt}}",
                negative_prompt="{{negative_prompt}}",
                width=512,
                height=512,
                steps=12,
                cfg=5.0,
                seed=1,
            ),
            enabled=True,
        )
        self.session.add(skill)
        self.session.commit()
        fake = FakeComfyUI()

        response = await self._run_generate(
            CanvasGenerateRequest(
                prompt="水墨山水",
                negative_prompt="模糊",
                skill_id=skill.id,
                width=900,
                height=600,
                seed=7,
                optimize_prompt=False,
            ),
            fake,
        )

        self.assertEqual(response.workflow_source, "local_skill")
        self.assertEqual(response.skill_id, skill.id)
        self.assertEqual(response.skill_name, "文生图演示 Skill")
        self.assertIsNone(response.checkpoint)
        workflow = fake.submitted[0]["prompt"]
        self.assertEqual(workflow["4"]["inputs"]["ckpt_name"], "skill_model.safetensors")
        self.assertEqual(workflow["6"]["inputs"]["text"], "水墨山水")
        self.assertEqual(workflow["7"]["inputs"]["text"], "模糊")
        self.assertEqual(workflow["5"]["inputs"]["width"], 900)
        self.assertEqual(workflow["5"]["inputs"]["height"], 600)
        self.assertEqual(workflow["3"]["inputs"]["seed"], 7)

    async def test_setup_required_when_no_comfyui_server(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            await CanvasService(self.session).generate(
                CanvasGenerateRequest(prompt="test", optimize_prompt=False)
            )
        self.assertEqual(ctx.exception.code, "setup_required")

    async def test_auto_picks_native_server_when_proxy_is_newer(self) -> None:
        native = self._create_server()
        self.server_service.create(
            ServerCreate(
                name="代理服务",
                base_url="http://127.0.0.1:8189",
                enabled=True,
                metadata={"provider_type": "comfy_api_proxy"},
            )
        )
        fake = FakeComfyUI()
        response = await self._run_generate(
            CanvasGenerateRequest(prompt="月光下的森林", optimize_prompt=False, seed=1),
            fake,
        )
        self.assertEqual(response.server_id, native.id)

    async def test_no_checkpoint_reports_clear_error(self) -> None:
        self._create_server()
        fake = FakeComfyUI(checkpoints=[])
        with self.assertRaises(ValidationError) as ctx:
            await self._run_generate(
                CanvasGenerateRequest(prompt="test", optimize_prompt=False),
                fake,
            )
        self.assertIn("Checkpoint", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()