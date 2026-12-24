from __future__ import annotations

import unittest

from app.skills.errors import SkillValidationError
from app.skills.models import AuditLog, Job
from app.skills.schemas import WorkflowImportRequest
from tests.skills._support import make_service, sample_skill_payload


class SkillServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.service, self.factory, self.session, self.storage, self.executor, self.tmp = make_service()

    async def asyncTearDown(self) -> None:
        self.session.close()
        if self.tmp is not None:
            self.tmp.cleanup()

    async def test_create_skill_and_audit(self) -> None:
        skill = self.service.create_skill(sample_skill_payload(), actor_id="tester")
        self.assertIsNotNone(skill.id)
        self.assertEqual(skill.name, "txt2img")
        audit = self.session.query(AuditLog).filter_by(action="skill.create").one()
        self.assertEqual(audit.actor_id, "tester")

    async def test_invalid_arguments_are_rejected(self) -> None:
        skill = self.service.create_skill(sample_skill_payload())
        with self.assertRaises(SkillValidationError):
            self.service.submit_job(skill.id, {"prompt": "", "unknown": "x"})

    async def test_submit_and_execute_job(self) -> None:
        skill = self.service.create_skill(sample_skill_payload())
        job = self.service.submit_job(skill.id, {"prompt": "a cat"})
        self.assertEqual(job.status, "queued")
        self.assertEqual(job.normalized_args["width"], 512)

        executed = await self.service.execute_job(job.id)
        self.assertEqual(executed.status, "succeeded")
        self.assertEqual(executed.outputs[0]["type"], "mock")

    async def test_audit_redacts_sensitive_arguments(self) -> None:
        skill = self.service.create_skill(sample_skill_payload())
        job = self.service.submit_job(
            skill.id, {"prompt": "a cat", "api_key": "secret-value"}
        )
        await self.service.execute_job(job.id)
        audit = self.session.query(AuditLog).filter_by(action="skill.execute", job_id=job.id).one()
        self.assertEqual(audit.args_summary["api_key"], "<redacted>")
        self.assertNotIn("secret-value", str(audit.args_summary))

    async def test_import_workflow_stores_controlled_file(self) -> None:
        payload = WorkflowImportRequest(
            **sample_skill_payload(name="imported-skill").model_dump(),
            workflow={"1": {"class_type": "KSampler", "inputs": {}}},
        )
        skill = self.service.import_workflow(payload)
        self.assertTrue(skill.workflow_path)
        workflow = self.storage.read_workflow(skill.workflow_path)
        self.assertEqual(workflow["1"]["class_type"], "KSampler")

    async def test_cancel_queued_job(self) -> None:
        skill = self.service.create_skill(sample_skill_payload())
        job = self.service.submit_job(skill.id, {"prompt": "a cat"})
        canceled = self.service.cancel_job(job.id, actor_id="tester")
        self.assertEqual(canceled.status, "canceled")
        self.assertTrue(canceled.cancel_requested is False)


if __name__ == "__main__":
    unittest.main()
