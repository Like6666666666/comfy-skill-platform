from __future__ import annotations

import unittest

import httpx

from app.providers.comfy.native_client import NativeComfyClient


class NativeComfyClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_submit_history_and_download_output(self) -> None:
        history_calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if request.method == "GET" and path == "/system_stats":
                return httpx.Response(200, json={"system": {"comfyui_version": "0.3.0"}})
            if request.method == "POST" and path == "/prompt":
                self.assertIn(b'"prompt"', request.content)
                return httpx.Response(200, json={"prompt_id": "prompt-1", "number": 1})
            if path == "/history/prompt-1":
                nonlocal history_calls
                history_calls += 1
                if history_calls == 1:
                    return httpx.Response(200, json={})
                return httpx.Response(
                    200,
                    json={
                        "prompt-1": {
                            "status": {"completed": True, "status_str": "success"},
                            "outputs": {
                                "9": {
                                    "images": [
                                        {"filename": "out.png", "subfolder": "", "type": "output"}
                                    ]
                                }
                            },
                        }
                    },
                )
            if path == "/view":
                self.assertEqual(request.url.params["filename"], "out.png")
                return httpx.Response(200, content=b"png-bytes", headers={"content-type": "image/png"})
            return httpx.Response(404, json={"error": "not found"})

        client = NativeComfyClient("http://127.0.0.1:8188", transport=httpx.MockTransport(handler))
        health = await client.health_check()
        self.assertTrue(health.healthy)
        self.assertEqual(health.status, "native_ok")

        submitted = await client.submit_workflow({"1": {"class_type": "KSampler"}})
        self.assertEqual(submitted["prompt_id"], "prompt-1")
        history = await client.wait_for_completion("prompt-1", timeout=2, poll_interval=0.01)
        outputs = await client.extract_outputs(history)
        self.assertEqual(len(outputs), 1)
        self.assertEqual(outputs[0].filename, "out.png")
        self.assertEqual(outputs[0].content, b"png-bytes")
        self.assertEqual(outputs[0].content_type, "image/png")
        await client.aclose()


if __name__ == "__main__":
    unittest.main()
