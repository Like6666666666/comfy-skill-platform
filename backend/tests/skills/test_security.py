from __future__ import annotations

import unittest

from app.skills.cli_adapter import build_cli_argv
from app.skills.errors import SkillValidationError
from app.skills.storage import WorkflowStorage


class SkillSecurityTests(unittest.TestCase):
    def test_workflow_path_traversal_is_rejected(self) -> None:
        storage = WorkflowStorage("/tmp/comfy-skill-test-storage")
        with self.assertRaises(Exception):
            storage.resolve_relative("../../etc/passwd")
        with self.assertRaises(Exception):
            storage.resolve_relative("/etc/passwd")

    def test_cli_argv_uses_array_and_rejects_injection(self) -> None:
        argv = build_cli_argv(
            "comfyui-skill",
            "local/txt2img",
            {"prompt": "hello; rm -rf /"},
            server_id="gpu-1",
        )
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[0], "comfyui-skill")
        self.assertIn("--args", argv)
        self.assertIn("--server", argv)
        self.assertEqual(argv[argv.index("--server") + 1], "gpu-1")

        for malicious in ("../evil", "-x", "bad;command", "bad$HOME"):
            with self.assertRaises(SkillValidationError):
                build_cli_argv("comfyui-skill", malicious, {})

    def test_saved_workflow_path_is_relative_and_safe(self) -> None:
        storage = WorkflowStorage("/tmp/comfy-skill-test-storage-2")
        relative = storage.save_workflow("skill-id", {"1": {"class_type": "KSampler"}})
        self.assertNotIn("..", relative)
        self.assertFalse(relative.startswith("/"))
        self.assertTrue(storage.resolve_relative(relative).is_file())


if __name__ == "__main__":
    unittest.main()
