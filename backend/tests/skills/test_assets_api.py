from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import get_db
from app.main import app
from app.orchestration.auth import Principal, get_current_principal


class SkillAssetsApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self.temp_dir.name) / "uploads"
        self.comfy_input_dir = Path(self.temp_dir.name) / "comfy-input"
        self.upload_dir.mkdir()
        self.comfy_input_dir.mkdir()

        self._old_upload_dir = os.environ.get("UPLOAD_STORAGE_DIR")
        self._old_comfy_input_dir = os.environ.get("COMFY_INPUT_DIR")
        os.environ["UPLOAD_STORAGE_DIR"] = str(self.upload_dir)
        os.environ["COMFY_INPUT_DIR"] = str(self.comfy_input_dir)

        app.dependency_overrides[get_db] = lambda: None
        app.dependency_overrides[get_current_principal] = lambda: Principal(
            user_id="test-admin", username="admin", role="admin"
        )
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        if self._old_upload_dir is None:
            os.environ.pop("UPLOAD_STORAGE_DIR", None)
        else:
            os.environ["UPLOAD_STORAGE_DIR"] = self._old_upload_dir
        if self._old_comfy_input_dir is None:
            os.environ.pop("COMFY_INPUT_DIR", None)
        else:
            os.environ["COMFY_INPUT_DIR"] = self._old_comfy_input_dir
        self.temp_dir.cleanup()

    def test_upload_download_and_copy_to_comfy_input(self) -> None:
        response = self.client.post(
            "/api/v1/skills/assets/upload",
            files={"file": ("reference.png", b"png-bytes", "image/png")},
            data={"copy_to_comfy_input": "true"},
        )

        self.assertEqual(response.status_code, 201, response.text)
        asset = response.json()
        self.assertEqual(asset["filename"], "reference.png")
        self.assertEqual(asset["size_bytes"], len(b"png-bytes"))
        self.assertTrue(asset["comfy_input_filename"])

        stored_file = self.upload_dir / asset["stored_filename"]
        self.assertTrue(stored_file.is_file())
        copied_file = self.comfy_input_dir / asset["comfy_input_filename"]
        self.assertTrue(copied_file.is_file())
        self.assertEqual(copied_file.read_bytes(), b"png-bytes")

        download = self.client.get(f"/api/v1/skills/assets/{asset['id']}")
        self.assertEqual(download.status_code, 200, download.text)
        self.assertEqual(download.content, b"png-bytes")

    def test_rejects_unsupported_extension(self) -> None:
        response = self.client.post(
            "/api/v1/skills/assets/upload",
            files={"file": ("malware.exe", b"binary", "application/octet-stream")},
        )

        self.assertEqual(response.status_code, 400, response.text)


if __name__ == "__main__":
    unittest.main()
