from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.deps import get_db
from app.main import app
from app.tokens.deps import get_token_service
from tests.tokens._support import make_service, sample_token_payload


class LlmProxyAuthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service, self.factory, self.session, self.gateway = make_service()
        app.state.session_factory = self.factory
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[get_token_service] = lambda: self.service
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.session.close()

    def test_internal_token_passes_real_rbac_and_proxy(self) -> None:
        issued = self.service.issue_token(sample_token_payload())

        response = self.client.post(
            "/api/v1/llm/chat/completions",
            headers={"Authorization": f"Bearer {issued.token}"},
            json={
                "model": "mock-model",
                "messages": [{"role": "user", "content": "hello"}],
            },
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["choices"][0]["message"]["content"], "mock response")

    def test_missing_authorization_is_rejected_by_real_rbac(self) -> None:
        response = self.client.post(
            "/api/v1/llm/chat/completions",
            json={"model": "mock-model", "messages": [{"role": "user", "content": "hi"}]},
        )

        self.assertEqual(response.status_code, 401, response.text)

    def test_invalid_internal_token_is_rejected(self) -> None:
        response = self.client.post(
            "/api/v1/llm/chat/completions",
            headers={"Authorization": "Bearer sk-internal-wrong"},
            json={"model": "mock-model", "messages": [{"role": "user", "content": "hi"}]},
        )

        self.assertEqual(response.status_code, 401, response.text)


if __name__ == "__main__":
    unittest.main()
