from __future__ import annotations

import json
import unittest

import httpx

from app.tokens.client import TokenGatewayClient
from app.tokens.config import TokenGatewayConfig
from app.tokens.credentials import StaticGatewayCredentialProvider
from app.tokens.errors import (
    GatewayAuthenticationError,
    GatewayCircuitOpenError,
    GatewayQuotaExceededError,
    GatewayRateLimitError,
    GatewayTimeoutError,
    GatewayUpstreamError,
)


class TokenGatewayClientTests(unittest.IsolatedAsyncioTestCase):
    def make_client(self, handler, **config_overrides):
        config = TokenGatewayConfig(
            base_url="http://gateway.test",
            max_retries=config_overrides.pop("max_retries", 0),
            retry_base_delay=0.0,
            retry_max_delay=0.0,
            circuit_failure_threshold=config_overrides.pop("circuit_failure_threshold", 5),
            circuit_reset_seconds=30.0,
            **config_overrides,
        )
        provider = StaticGatewayCredentialProvider(default="test-gateway-key")
        transport = httpx.MockTransport(handler)
        return TokenGatewayClient(config, provider, transport)

    async def test_successful_chat_completion_sends_bearer(self):
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["authorization"] = request.headers.get("authorization")
            seen["body"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-1",
                    "model": "gpt-4o-mini",
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
                },
            )

        client = self.make_client(handler)
        async with client:
            result = await client.chat_completion(
                {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
            )

        self.assertEqual(result["usage"]["total_tokens"], 3)
        self.assertTrue(seen["url"].endswith("/v1/chat/completions"))
        self.assertEqual(seen["authorization"], "Bearer test-gateway-key")
        self.assertEqual(seen["body"]["model"], "gpt-4o-mini")

    async def test_authentication_failure_maps_to_error_without_secret(self):
        requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(401, json={"error": {"message": "invalid gateway key"}})

        client = self.make_client(handler)
        async with client:
            with self.assertRaises(GatewayAuthenticationError) as ctx:
                await client.chat_completion(
                    {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
                )

        self.assertEqual(len(requests), 1)
        self.assertNotIn("test-gateway-key", str(ctx.exception))

    async def test_rate_limit_retries_then_succeeds(self):
        count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal count
            count += 1
            if count == 1:
                return httpx.Response(429, json={"error": {"message": "rate limited"}})
            return httpx.Response(200, json={"choices": [], "usage": {"total_tokens": 1}})

        client = self.make_client(handler, max_retries=1)
        async with client:
            result = await client.chat_completion(
                {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
            )

        self.assertEqual(count, 2)
        self.assertEqual(result["usage"]["total_tokens"], 1)

    async def test_timeout_maps_to_gateway_timeout(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timed out")

        client = self.make_client(handler)
        async with client:
            with self.assertRaises(GatewayTimeoutError):
                await client.chat_completion(
                    {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
                )

    async def test_quota_exceeded_is_not_retried(self):
        count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal count
            count += 1
            return httpx.Response(
                429,
                json={"error": {"code": "insufficient_quota", "message": "quota exceeded"}},
            )

        client = self.make_client(handler, max_retries=3)
        async with client:
            with self.assertRaises(GatewayQuotaExceededError):
                await client.chat_completion(
                    {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
                )

        self.assertEqual(count, 1)

    async def test_circuit_opens_after_repeated_upstream_failures(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"error": {"message": "server error"}})

        client = self.make_client(handler, max_retries=0, circuit_failure_threshold=2)
        async with client:
            with self.assertRaises(GatewayUpstreamError):
                await client.chat_completion(
                    {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
                )
            with self.assertRaises(GatewayUpstreamError):
                await client.chat_completion(
                    {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
                )
            with self.assertRaises(GatewayCircuitOpenError):
                await client.chat_completion(
                    {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}
                )


if __name__ == "__main__":
    unittest.main()
