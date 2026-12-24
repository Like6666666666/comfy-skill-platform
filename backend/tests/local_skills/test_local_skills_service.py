from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.local_skills.models import LocalSkillPackage  # noqa: F401
from app.local_skills.service import LocalSkillService


class LocalSkillServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage_root = Path(self.temp_dir.name) / "local-skills"
        self._old_storage = os.environ.get("LOCAL_SKILL_STORAGE_DIR")
        os.environ["LOCAL_SKILL_STORAGE_DIR"] = str(self.storage_root)

        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        self.session = sessionmaker(bind=engine, expire_on_commit=False)()
        self.service = LocalSkillService(self.session)

    def tearDown(self) -> None:
        if self._old_storage is None:
            os.environ.pop("LOCAL_SKILL_STORAGE_DIR", None)
        else:
            os.environ["LOCAL_SKILL_STORAGE_DIR"] = self._old_storage
        self.temp_dir.cleanup()

    async def test_import_zip_with_manifest_markdown_and_workflow(self) -> None:
        workflow = {"6": {"class_type": "CLIPTextEncode", "inputs": {"text": "old"}}}
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w") as archive:
            archive.writestr("SKILL.md", "# 测试 Skill\n\n用于单元测试。")
            archive.writestr("manifest.json", json.dumps({"name": "测试 Skill", "version": "1.2.3"}))
            archive.writestr("workflow.json", json.dumps(workflow))
        zip_buffer.seek(0)
        upload = UploadFile(filename="skill.zip", file=zip_buffer)

        package = await self.service.import_package(upload, enabled=True)

        self.assertEqual(package.name, "测试 Skill")
        self.assertEqual(package.version, "1.2.3")
        self.assertTrue(package.workflow_json)
        self.assertIn("测试 Skill", package.skill_markdown)
        self.assertTrue(Path(package.storage_dir).is_dir())

        ai_view = self.service.read_for_ai(package)
        self.assertEqual(ai_view["name"], "测试 Skill")
        self.assertTrue(ai_view["has_workflow"])

        self.service.delete(package.id)
        self.assertFalse(Path(package.storage_dir).exists())

    async def test_import_single_json_workflow(self) -> None:
        workflow = {"3": {"class_type": "KSampler", "inputs": {"seed": 1}}}
        upload = UploadFile(
            filename="workflow.json",
            file=io.BytesIO(json.dumps(workflow).encode()),
        )
        package = await self.service.import_package(upload)
        self.assertTrue(package.workflow_json)
        self.assertEqual(package.source_filename, "workflow.json")


if __name__ == "__main__":
    unittest.main()
