from __future__ import annotations

import unittest

from app.assistant.service import inject_workflow


class WorkflowInjectionTests(unittest.TestCase):
    def test_explicit_mapping_takes_precedence(self) -> None:
        workflow = {
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "old"}},
            "3": {"class_type": "KSampler", "inputs": {"seed": 1}},
            "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512}},
        }
        result = inject_workflow(
            workflow,
            {"prompt": "一只猫", "seed": 42, "width": 1024, "height": 768},
            {"prompt": "6.text", "seed": "3.seed", "width": "5.width", "height": "5.height"},
        )
        self.assertEqual(result["6"]["inputs"]["text"], "一只猫")
        self.assertEqual(result["3"]["inputs"]["seed"], 42)
        self.assertEqual(result["5"]["inputs"]["width"], 1024)
        self.assertEqual(result["5"]["inputs"]["height"], 768)

    def test_heuristic_injects_common_nodes_and_placeholders(self) -> None:
        workflow = {
            "1": {"class_type": "CLIPTextEncode", "_meta": {"title": "Positive Prompt"}, "inputs": {"text": ""}},
            "2": {"class_type": "CLIPTextEncode", "_meta": {"title": "Negative Prompt"}, "inputs": {"text": ""}},
            "3": {"class_type": "KSampler", "inputs": {"seed": 0}},
            "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512}},
            "5": {"class_type": "Text", "inputs": {"text": "{{prompt}} {{width}}x{{height}}"}},
        }
        result = inject_workflow(
            workflow,
            {"prompt": "赛博城市", "negative_prompt": "模糊", "seed": 7, "width": 1280, "height": 720},
        )
        self.assertEqual(result["1"]["inputs"]["text"], "赛博城市")
        self.assertEqual(result["2"]["inputs"]["text"], "模糊")
        self.assertEqual(result["3"]["inputs"]["seed"], 7)
        self.assertEqual(result["4"]["inputs"]["width"], 1280)
        self.assertEqual(result["4"]["inputs"]["height"], 720)
        self.assertIn("赛博城市 1280x720", result["5"]["inputs"]["text"])

    def test_does_not_mutate_original_workflow(self) -> None:
        workflow = {"6": {"class_type": "CLIPTextEncode", "inputs": {"text": "old"}}}
        inject_workflow(workflow, {"prompt": "new"}, {"prompt": "6.text"})
        self.assertEqual(workflow["6"]["inputs"]["text"], "old")


if __name__ == "__main__":
    unittest.main()
