from __future__ import annotations

import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.settings.models import ModelProvider  # noqa: F401
from app.settings.schemas import ProviderCreate, ProviderUpdate
from app.settings.service import ModelProviderService, mask_api_key


class ModelProviderServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        self.session = sessionmaker(bind=engine, expire_on_commit=False)()
        self.service = ModelProviderService(self.session)

    def test_create_mask_update_and_default_switch(self) -> None:
        provider = self.service.create(
            ProviderCreate(
                name="DeepSeek",
                vendor="deepseek",
                mode="direct",
                base_url="https://api.deepseek.com/v1/",
                api_key="sk-secret-123456",
                default_model="deepseek-chat",
                is_default=True,
            )
        )
        self.assertEqual(provider.base_url, "https://api.deepseek.com/v1")
        self.assertEqual(mask_api_key(provider.api_key), "sk-****3456")

        second = self.service.create(
            ProviderCreate(
                name="Bailian",
                vendor="bailian",
                mode="direct",
                base_url="https://dashscope.example/v1",
                api_key="sk-bailian",
                default_model="qwen-plus",
                is_default=True,
            )
        )
        self.session.refresh(provider)
        self.assertTrue(second.is_default)
        self.assertFalse(provider.is_default)

        updated = self.service.update(
            provider.id,
            ProviderUpdate(default_model="deepseek-reasoner", api_key=""),
        )
        self.assertEqual(updated.default_model, "deepseek-reasoner")
        self.assertEqual(updated.api_key, "sk-secret-123456")

        resolved = self.service.resolve(None)
        self.assertEqual(resolved.id, second.id)

    def test_resolve_missing_provider_raises_validation_error(self) -> None:
        from app.orchestration.errors import ValidationError

        with self.assertRaises(ValidationError):
            self.service.resolve(None)


if __name__ == "__main__":
    unittest.main()
