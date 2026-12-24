from __future__ import annotations

import unittest

from app.providers.comfy import (
    ComfyClientRouter,
    InMemoryServerRegistry,
    MockComfyClient,
    ServerConfig,
)


class ComfyClientRouterTests(unittest.IsolatedAsyncioTestCase):
    async def test_routes_by_server_id_and_caches_client(self) -> None:
        registry = InMemoryServerRegistry(
            [
                ServerConfig(
                    server_id="gpu-1",
                    base_url="http://comfy-proxy-gpu-1.internal:8189",
                    token="router-token",
                )
            ]
        )
        created: list[tuple[str, str | None]] = []

        def factory(server: ServerConfig, token: str | None) -> MockComfyClient:
            created.append((server.server_id, token))
            return MockComfyClient(base_url=server.base_url, token=token or "mock")

        router = ComfyClientRouter(registry, client_factory=factory)
        first = await router.get_client("gpu-1")
        second = await router.get_client("gpu-1")

        self.assertIs(first, second)
        self.assertEqual(created, [("gpu-1", "router-token")])
        await router.aclose()

    async def test_mock_client_supports_submit_and_poll(self) -> None:
        client = MockComfyClient()
        submitted = await client.submit_workflow({"1": {"class_type": "KSampler"}})
        final = await client.wait_for_job(submitted.job_id, sleep=_noop)

        self.assertEqual(final.status, "succeeded")
        self.assertTrue(final.outputs)
        await client.aclose()


async def _noop(_delay: float) -> None:
    return None


if __name__ == "__main__":
    unittest.main()
