from __future__ import annotations

import os
import unittest

from app.orchestration.models import Server
from app.providers.comfy.db_registry import SqlAlchemyServerRegistry
from app.providers.comfy.errors import ConfigurationError
from tests.skills._support import make_session_factory


class SqlAlchemyServerRegistryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._old_token = os.environ.get("COMFY_API_TOKEN")
        os.environ["COMFY_API_TOKEN"] = "test-comfy-token"
        self.factory = make_session_factory()

    def tearDown(self) -> None:
        if self._old_token is None:
            os.environ.pop("COMFY_API_TOKEN", None)
        else:
            os.environ["COMFY_API_TOKEN"] = self._old_token

    async def test_resolves_enabled_server_with_secret(self) -> None:
        session = self.factory()
        server = Server(
            name="gpu-1",
            base_url="http://127.0.0.1:8189",
            credential_ref="COMFY_API_TOKEN",
            enabled=True,
            metadata_json={"region": "local"},
        )
        session.add(server)
        session.commit()
        server_id = server.id
        session.close()

        registry = SqlAlchemyServerRegistry(self.factory)
        config = await registry.get(server_id)

        self.assertEqual(config.server_id, server_id)
        self.assertEqual(config.base_url, "http://127.0.0.1:8189")
        self.assertEqual(config.token, "test-comfy-token")
        self.assertEqual(config.metadata["region"], "local")
        self.assertNotIn("test-comfy-token", repr(config))

    async def test_rejects_missing_and_disabled_servers(self) -> None:
        registry = SqlAlchemyServerRegistry(self.factory)

        with self.assertRaises(ConfigurationError):
            await registry.get("missing-server")

        session = self.factory()
        server = Server(
            name="disabled",
            base_url="http://127.0.0.1:8189",
            enabled=False,
            metadata_json={},
        )
        session.add(server)
        session.commit()
        server_id = server.id
        session.close()

        with self.assertRaises(ConfigurationError):
            await registry.get(server_id)


if __name__ == "__main__":
    unittest.main()
