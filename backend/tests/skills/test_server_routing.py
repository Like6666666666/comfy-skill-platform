from __future__ import annotations

import unittest

from app.skills.executor import ExecutionContext
from tests.skills._support import make_service, sample_skill_payload


class CaptureExecutor:
    def __init__(self) -> None:
        self.contexts: list[ExecutionContext] = []

    async def execute(self, skill, args, context: ExecutionContext):
        self.contexts.append(context)
        return [{"type": "mock", "server_id": context.server_id}]

    async def cancel(self, job_id: str, *, server_id: str | None = None) -> None:
        return None


class SkillServerRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_job_server_id_is_passed_to_executor(self) -> None:
        service, _factory, session, _storage, _executor, _tmp = make_service()
        executor = CaptureExecutor()
        service.executor = executor
        skill = service.create_skill(sample_skill_payload(runtime_type="comfy_api"))

        job = service.submit_job(
            skill.id,
            {"prompt": "a cat"},
            server_id="server-123",
        )
        await service.execute_job(job.id)

        self.assertEqual(len(executor.contexts), 1)
        self.assertEqual(executor.contexts[0].server_id, "server-123")
        refreshed = service.get_job(job.id)
        self.assertEqual(refreshed.status, "succeeded")
        self.assertEqual(refreshed.server_id, "server-123")
        session.close()


if __name__ == "__main__":
    unittest.main()
