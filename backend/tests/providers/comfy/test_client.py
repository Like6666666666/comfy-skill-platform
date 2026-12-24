from __future__ import annotations

import asyncio
import unittest

import httpx

from app.providers.comfy import (
    ComfyAuthenticationError,
    ComfyClient,
    ComfyConnectionError,
    ComfyTimeoutError,
    ComfyWorkflowValidationError,
)


async def no_sleep(_delay: float) -> None:
    return None


def make_client(handler, **kwargs) -> ComfyClient:
    return ComfyClient(
        "http://comfy-proxy.internal:8189",
        "test-token",
        transport=httpx.MockTransport(handler),
        max_retries=0,
        **kwargs,
    )


class ComfyClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_submit_poll_and_download_success(self) -> None:
        get_calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.headers["authorization"], "Bearer test-token")
            path = request.url.path

            if request.method == "POST" and path == "/api/v2/jobs":
                self.assertIn(b"workflow", request.content)
                return httpx.Response(
                    201,
                    json={
                        "id": "job-1",
                        "status": "queued",
                        "timings": {"submitted_at": "2026-12-06T00:00:00Z"},
                    },
                )

            if path == "/api/v2/jobs/job-1":
                nonlocal get_calls
                get_calls += 1
                if get_calls == 1:
                    return httpx.Response(200, json={"id": "job-1", "status": "running"})
                return httpx.Response(
                    200,
                    json={
                        "id": "job-1",
                        "status": "succeeded",
                        "outputs": [
                            {
                                "id": "asset-1",
                                "filename": "a.png",
                                "url": "/api/v2/assets/asset-1/content",
                                "content_type": "image/png",
                                "size_bytes": 3,
                            }
                        ],
                        "timings": {"finished_at": "2026-12-06T00:00:01Z"},
                    },
                )

            if path == "/api/v2/assets/asset-1/content":
                return httpx.Response(
                    200,
                    content=b"png",
                    headers={
                        "content-type": "image/png",
                        "content-disposition": 'attachment; filename="a.png"',
                    },
                )

            return httpx.Response(404, json={"error": {"code": "not_found"}})

        client = make_client(handler, poll_interval=0.01, poll_max_interval=0.01)
        with self.assertLogs("app.providers.comfy.client", level="DEBUG") as logs:
            submitted = await client.submit_workflow({"1": {"class_type": "KSampler"}})
            self.assertEqual(submitted.job_id, "job-1")
            final = await client.wait_for_job("job-1", sleep=no_sleep)
            asset = await client.download_asset("asset-1")

        self.assertEqual(final.status, "succeeded")
        self.assertEqual(final.outputs[0].asset_id, "asset-1")
        self.assertEqual(final.outputs[0].filename, "a.png")
        self.assertEqual(asset.content, b"png")
        self.assertNotIn("test-token", "\n".join(logs.output))
        await client.aclose()

    async def test_health_check(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/api/v2/health")
            return httpx.Response(200, json={"status": "ok"})

        client = make_client(handler)
        health = await client.health_check()
        self.assertTrue(health.healthy)
        self.assertEqual(health.status, "ok")
        await client.aclose()

    async def test_authentication_failure_maps_to_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401,
                json={"error": {"code": "unauthorized", "message": "invalid bearer token"}},
            )

        client = make_client(handler)
        with self.assertRaises(ComfyAuthenticationError) as context:
            await client.submit_workflow({"1": {"class_type": "KSampler"}})

        self.assertEqual(context.exception.code, "authentication_failed")
        self.assertNotIn("test-token", str(context.exception))
        await client.aclose()

    async def test_timeout_maps_to_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"id": "job-timeout", "status": "running"})

        client = make_client(handler)
        with self.assertRaises(ComfyTimeoutError) as context:
            await client.wait_for_job(
                "job-timeout",
                timeout=0.01,
                poll_interval=0.01,
                poll_max_interval=0.01,
                sleep=asyncio.sleep,
            )

        self.assertEqual(context.exception.code, "job_timeout")
        self.assertEqual(context.exception.job_id, "job-timeout")
        await client.aclose()

    async def test_workflow_validation_failure_maps_to_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                422,
                json={"error": {"code": "invalid_workflow", "message": "missing class_type"}},
            )

        client = make_client(handler)
        with self.assertRaises(ComfyWorkflowValidationError) as context:
            await client.submit_workflow({"1": {"class_type": "KSampler"}})

        self.assertEqual(context.exception.code, "workflow_validation_failed")
        self.assertIn("missing class_type", context.exception.message)
        await client.aclose()

    async def test_connection_failure_maps_to_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        client = make_client(handler)
        with self.assertRaises(ComfyConnectionError) as context:
            await client.submit_workflow({"1": {"class_type": "KSampler"}})

        self.assertEqual(context.exception.code, "connection_failed")
        await client.aclose()


if __name__ == "__main__":
    unittest.main()
