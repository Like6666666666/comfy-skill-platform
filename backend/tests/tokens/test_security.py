from __future__ import annotations

import unittest
from pathlib import Path

import httpx

from app.tokens.client import TokenGatewayClient
from app.tokens.config import TokenGatewayConfig
from app.tokens.credentials import StaticGatewayCredentialProvider
from app.tokens.errors import GatewayAuthenticationError
from app.tokens.models import ApiToken
from app.tokens.schemas import ChatCompletionRequest
from app.tokens.service import TokenService
from tests.tokens._support import make_session_factory, sample_token_payload

BACKEND_ROOT = Path(__file__).resolve().parents[2]
TOKEN_PACKAGE = BACKEND_ROOT / "app" / "tokens"


class TokenSecurityTests(unittest.IsolatedAsyncioTestCase):
    def test_no_hardcoded_real_looking_keys_in_token_package(self):
        for path in TOKEN_PACKAGE.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"sk-[A-Za-z0-9]{20,}", f"possible hardcoded key in {path}")

    async def test_upstream_error_message_is_redacted(self):
        secret = "sk-gateway-secret-1234567890"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401,
                json={"error": {"message": f"invalid credential {secret}"}},
            )

        config = TokenGatewayConfig(base_url="http://gateway.test", max_retries=0)
        client = TokenGatewayClient(
            config,
            StaticGatewayCredentialProvider(default=secret),
            httpx.MockTransport(handler),
        )
        async with client:
            with self.assertRaises(GatewayAuthenticationError) as ctx:
                await client.chat_completion(
                    {"model": "mock", "messages": [{"role": "user", "content": "hi"}]}
                )

        self.assertNotIn(secret, str(ctx.exception))

    async def test_audit_and_database_do_not_store_gateway_secret(self):
        secret = "sk-gateway-secret-1234567890"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                },
            )

        factory = make_session_factory()
        session = factory()
        config = TokenGatewayConfig(base_url="http://gateway.test", max_retries=0)
        client = TokenGatewayClient(
            config,
            StaticGatewayCredentialProvider(default=secret),
            httpx.MockTransport(handler),
        )
        service = TokenService(session, client)
        issued = service.issue_token(sample_token_payload())

        await service.chat_completion(
            issued,
            ChatCompletionRequest(model="mock", messages=[{"role": "user", "content": "hi"}]),
        )

        token_row = session.get(ApiToken, issued.id)
        audit_row = service.list_usage(token_id=issued.id)[0]
        self.assertNotIn(secret, str(token_row.__dict__))
        self.assertNotIn(secret, str(audit_row.__dict__))
        session.close()


if __name__ == "__main__":
    unittest.main()
