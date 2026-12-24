from __future__ import annotations

import unittest

from app.skills.errors import SkillExecutionError
from app.skills.executor import RetryPolicy
from app.skills.models import Job
from app.skills.service import SkillService
from app.skills.worker import SkillWorker
from tests.skills._support import make_service, sample_skill_payload


class SkillWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.service, self.factory, self.session, self.storage, self.executor, self.tmp = make_service()
        self.skill = self.service.create_skill(sample_skill_payload())

    async def asyncTearDown(self) -> None:
        self.session.close()
        if self.tmp is not None:
            self.tmp.cleanup()

    def _worker(self) -> SkillWorker:
        return SkillWorker(
            self.factory,
            lambda session: SkillService(session, self.storage, self.executor),
            poll_interval=0.01,
            retry_policy=RetryPolicy(base_delay=0.0, max_delay=0.0),
        )

    async def test_worker_consumes_queued_job(self) -> None:
        job = self.service.submit_job(self.skill.id, {"prompt": "a cat"})
        worker = self._worker()
        processed = await worker.run_once()
        self.assertEqual(processed, 1)

        session = self.factory()
        refreshed = session.get(Job, job.id)
        self.assertEqual(refreshed.status, "succeeded")
        self.assertTrue(refreshed.outputs)
        session.close()

    async def test_worker_requeues_retryable_failure(self) -> None:
        job = self.service.submit_job(self.skill.id, {"prompt": "a cat"})
        self.executor.scripted_results[job.id] = SkillExecutionError(
            "temporary upstream failure", code="server_error"
        )
        worker = self._worker()

        await worker.run_once()
        session = self.factory()
        first = session.get(Job, job.id)
        self.assertEqual(first.status, "queued")
        self.assertEqual(first.retry_count, 1)
        session.close()

        self.executor.scripted_results[job.id] = [{"type": "mock", "ok": True}]
        await worker.run_once()
        session = self.factory()
        second = session.get(Job, job.id)
        self.assertEqual(second.status, "succeeded")
        self.assertEqual(second.outputs[0]["ok"], True)
        session.close()


if __name__ == "__main__":
    unittest.main()
