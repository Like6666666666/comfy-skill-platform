"""Mock token gateway for local development and unit tests."""

from __future__ import annotations

from typing import Any


class MockTokenGateway:
    def __init__(
        self,
        response: dict[str, Any] | None = None,
        error: Exception | None = None,
        usage: dict[str, int] | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.usage = usage or {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}
        self.calls: list[dict[str, Any]] = []

    async def chat_completion(
        self,
        payload: dict[str, Any],
        *,
        credential_ref: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "model": payload.get("model"),
                "credential_ref": credential_ref,
                "request_id": request_id,
            }
        )
        if self.error is not None:
            raise self.error
        if self.response is not None:
            return self.response
        return {
            "id": "chatcmpl-mock",
            "object": "chat.completion",
            "model": payload.get("model", "mock-model"),
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "mock response"},
                    "finish_reason": "stop",
                }
            ],
            "usage": self.usage,
        }

    async def list_models(
        self,
        *,
        credential_ref: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return {"object": "list", "data": [{"id": "mock-model", "object": "model"}]}

    async def health_check(self, *, credential_ref: str | None = None) -> dict[str, Any]:
        return {"status": "ok", "models": 1}

    async def aclose(self) -> None:
        return None
