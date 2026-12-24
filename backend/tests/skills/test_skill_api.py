from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.deps import get_db
from app.main import app
from app.orchestration.auth import Principal, get_current_principal
from app.skills.deps import get_skill_service
from tests.skills._support import make_service, sample_skill_payload


class SkillApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service, self.factory, self.session, self.storage, self.executor, self.tmp = make_service()
        app.state.session_factory = self.factory
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[get_skill_service] = lambda: self.service
        app.dependency_overrides[get_current_principal] = lambda: Principal(
            user_id="test-admin", username="admin", role="admin"
        )
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.session.close()
        if self.tmp is not None:
            self.tmp.cleanup()

    def test_create_skill_and_import_workflow(self) -> None:
        response = self.client.post("/api/v1/skills", json=sample_skill_payload().model_dump())
        self.assertEqual(response.status_code, 201, response.text)
        skill_id = response.json()["id"]

        import_response = self.client.post(
            "/api/v1/skills/import-workflow",
            json={
                **sample_skill_payload(name="imported-skill").model_dump(),
                "workflow": {"1": {"class_type": "KSampler", "inputs": {}}},
            },
        )
        self.assertEqual(import_response.status_code, 201, import_response.text)
        self.assertTrue(import_response.json()["workflow_path"])

        detail = self.client.get(f"/api/v1/skills/{skill_id}")
        self.assertEqual(detail.status_code, 200)

    def test_invalid_invoke_returns_422(self) -> None:
        skill = self.service.create_skill(sample_skill_payload())
        response = self.client.post(
            f"/api/v1/skills/{skill.id}/invoke",
            json={"args": {"prompt": "", "unexpected": True}},
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "skill_validation_failed")

    def test_submit_and_blocking_invoke(self) -> None:
        skill = self.service.create_skill(sample_skill_payload())

        submit = self.client.post(
            f"/api/v1/skills/{skill.id}/submit",
            json={"args": {"prompt": "a cat"}},
        )
        self.assertEqual(submit.status_code, 202, submit.text)
        job_id = submit.json()["job_id"]
        self.assertEqual(submit.json()["status"], "queued")

        job_response = self.client.get(f"/api/v1/jobs/{job_id}")
        self.assertEqual(job_response.status_code, 200)

        invoke = self.client.post(
            f"/api/v1/skills/{skill.id}/invoke",
            json={"args": {"prompt": "a dog"}},
        )
        self.assertEqual(invoke.status_code, 200, invoke.text)
        body = invoke.json()
        self.assertEqual(body["skill_id"], skill.id)
        self.assertEqual(body["status"], "succeeded")
        self.assertTrue(body["outputs"])

        audits = self.client.get("/api/v1/audit-logs", params={"skill_id": skill.id})
        self.assertEqual(audits.status_code, 200)
        self.assertTrue(audits.json())

    def test_cancel_job_endpoint(self) -> None:
        skill = self.service.create_skill(sample_skill_payload())
        job = self.service.submit_job(skill.id, {"prompt": "a cat"})
        response = self.client.post(f"/api/v1/jobs/{job.id}/cancel")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "canceled")


if __name__ == "__main__":
    unittest.main()
