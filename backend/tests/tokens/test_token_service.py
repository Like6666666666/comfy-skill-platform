from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from app.tokens.errors import (
    GatewayAuthenticationError,
    InternalTokenError,
    InternalTokenExpiredError,
    InternalTokenRevokedError,
    TokenQuotaExceededError,
)
from app.tokens.models import ApiToken
from app.tokens.mock import MockTokenGateway
from app.tokens.schemas import ChatCompletionRequest, TokenRead
from tests.tokens._support import make_service, sample_token_payload


class TokenServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.service, self.factory, self.session, self.gateway = make_service()

    def tearDown(self) -> None:
        self.session.close()

    def test_issue_token_stores_hash_and_returns_plaintext_once(self):
        result = self.service.issue_token(sample_token_payload(), actor_id="tester")

        self.assertTrue(result.token.startswith("sk-internal-"))
        row = self.session.get(ApiToken, result.id)
        self.assertIsNotNone(row)
        self.assertNotEqual(row.token_hash, result.token)
        self.assertEqual(row.token_prefix, result.token[:18])
        self.assertNotIn("token_hash", TokenRead.model_validate(result).model_dump())

    def test_authenticate_accepts_valid_token_and_rejects_wrong_token(self):
        issued = self.service.issue_token(sample_token_payload())
        token = self.service.authenticate(f"Bearer {issued.token}")
        self.assertEqual(token.id, issued.id)

        with self.assertRaises(InternalTokenError):
            self.service.authenticate("Bearer sk-internal-wrong")

    def test_expired_and_revoked_tokens_are_rejected(self):
        expired = self.service.issue_token(
            sample_token_payload(name="expired", expires_at=datetime.now(timezone.utc) - timedelta(days=1))
        )
        with self.assertRaises(InternalTokenExpiredError):
            self.service.authenticate(f"Bearer {expired.token}")

        revoked = self.service.issue_token(sample_token_payload(name="revoked"))
        self.service.revoke_token(revoked.id)
        with self.assertRaises(InternalTokenRevokedError):
            self.service.authenticate(f"Bearer {revoked.token}")

    async def test_chat_completion_updates_usage_and_writes_audit(self):
        token = self.service.issue_token(sample_token_payload(quota_limit=1000))
        request = ChatCompletionRequest(
            model="mock-model", messages=[{"role": "user", "content": "hello"}]
        )

        response = await self.service.chat_completion(token, request, request_id="req-1")
        self.assertEqual(response["usage"]["total_tokens"], 3)

        row = self.session.get(ApiToken, token.id)
        self.assertEqual(row.used_tokens, 3)
        self.assertEqual(row.used_quota, 3)

        logs = self.service.list_usage(token_id=token.id)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].status, "success")
        self.assertEqual(logs[0].model, "mock-model")
        self.assertEqual(logs[0].total_tokens, 3)
        self.assertEqual(logs[0].request_id, "req-1")

    async def test_quota_exceeded_blocks_next_call(self):
        token = self.service.issue_token(sample_token_payload(quota_limit=1))
        request = ChatCompletionRequest(
            model="mock-model", messages=[{"role": "user", "content": "hello"}]
        )

        await self.service.chat_completion(token, request)
        with self.assertRaises(TokenQuotaExceededError):
            await self.service.chat_completion(token, request)

    async def test_failed_call_writes_failed_audit(self):
        gateway = MockTokenGateway(error=GatewayAuthenticationError("upstream invalid key"))
        service, _, session, _ = make_service(gateway=gateway)
        token = service.issue_token(sample_token_payload())

        with self.assertRaises(GatewayAuthenticationError):
            await service.chat_completion(
                token,
                ChatCompletionRequest(model="mock-model", messages=[{"role": "user", "content": "hi"}]),
            )

        logs = service.list_usage(token_id=token.id)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].status, "failed")
        self.assertEqual(logs[0].error_code, "gateway_authentication_failed")
        session.close()


if __name__ == "__main__":
    unittest.main()
