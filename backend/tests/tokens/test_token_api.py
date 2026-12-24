from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.deps import get_db
from app.main import app
from app.orchestration.auth import Principal, get_current_principal
from app.tokens.deps import get_token_service
from app.tokens.errors import GatewayAuthenticationError
from tests.tokens._support import make_service, sample_token_payload


class TokenApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service, self.factory, self.session, self.gateway = make_service()
        app.state.session_factory = self.factory
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[get_token_service] = lambda: self.service
        app.dependency_overrides[get_current_principal] = lambda: Principal(
            user_id="test-admin", username="admin", role="admin"
        )
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.session.close()

    def test_issue_token_proxy_chat_and_query_usage(self):
        response = self.client.post("/api/v1/tokens", json=sample_token_payload().model_dump(mode="json"))
        self.assertEqual(response.status_code, 201, response.text)
        token = response.json()["token"]
        token_id = response.json()["id"]
        self.assertNotIn("token_hash", response.json())

        chat = self.client.post(
            "/api/v1/llm/chat/completions",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "model": "mock-model",
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        self.assertEqual(chat.status_code, 200, chat.text)
        self.assertEqual(chat.json()["choices"][0]["message"]["content"], "mock response")

        usage = self.client.get(f"/api/v1/tokens/{token_id}/usage")
        self.assertEqual(usage.status_code, 200, usage.text)
        self.assertEqual(usage.json()[0]["total_tokens"], 3)

    def test_missing_and_invalid_token_are_rejected(self):
        response = self.client.post(
            "/api/v1/llm/chat/completions",
            json={"model": "mock-model", "messages": [{"role": "user", "content": "hi"}]},
        )
        self.assertEqual(response.status_code, 401)

        response = self.client.post(
            "/api/v1/llm/chat/completions",
            headers={"Authorization": "Bearer sk-internal-wrong"},
            json={"model": "mock-model", "messages": [{"role": "user", "content": "hi"}]},
        )
        self.assertEqual(response.status_code, 401)

    def test_gateway_failure_is_normalized(self):
        issued = self.client.post("/api/v1/tokens", json=sample_token_payload().model_dump(mode="json"))
        token = issued.json()["token"]
        self.gateway.error = GatewayAuthenticationError("upstream auth failed")

        response = self.client.post(
            "/api/v1/llm/chat/completions",
            headers={"Authorization": f"Bearer {token}"},
            json={"model": "mock-model", "messages": [{"role": "user", "content": "hi"}]},
        )
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["code"], "gateway_authentication_failed")


if __name__ == "__main__":
    unittest.main()
