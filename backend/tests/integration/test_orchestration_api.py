from __future__ import annotations

import asyncio
import unittest

from app.orchestration.events import JobEventService
from app.skills.executor import MockSkillExecutor
from app.skills.service import SkillService
from tests.integration._support import IntegrationContext, sample_skill_payload


class OrchestrationIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ctx = IntegrationContext()
        self.admin_token = self.ctx.login("admin", "AdminPass123!")
        self.operator_token = self.ctx.login("operator", "OperatorPass123!")
        self.viewer_token = self.ctx.login("viewer", "ViewerPass123!")

    def tearDown(self) -> None:
        self.ctx.close()

    def test_health_is_public(self) -> None:
        response = self.ctx.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_authentication_required(self) -> None:
        response = self.ctx.client.get("/api/v1/skills")
        self.assertEqual(response.status_code, 401)
        body = response.json()
        self.assertIn("request_id", body)
        self.assertNotIn("stack", body)

    def test_rbac_blocks_viewer_write_and_allows_operator(self) -> None:
        blocked = self.ctx.client.post(
            "/api/v1/skills",
            json=sample_skill_payload(),
            headers=self.ctx.auth_headers(self.viewer_token),
        )
        self.assertEqual(blocked.status_code, 403)

        blocked_job = self.ctx.client.post(
            "/api/v1/jobs",
            json={"skill_id": "missing", "args": {"prompt": "x"}},
            headers=self.ctx.auth_headers(self.viewer_token),
        )
        self.assertEqual(blocked_job.status_code, 403)

        created = self.ctx.client.post(
            "/api/v1/skills",
            json=sample_skill_payload(),
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["name"], "integration-txt2img")

    def test_job_lifecycle_events_and_audit(self) -> None:
        skill_response = self.ctx.client.post(
            "/api/v1/skills",
            json=sample_skill_payload(),
            headers=self.ctx.auth_headers(self.operator_token),
        )
        skill_id = skill_response.json()["id"]

        submit = self.ctx.client.post(
            "/api/v1/jobs",
            json={"skill_id": skill_id, "args": {"prompt": "a cat"}},
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(submit.status_code, 202, submit.text)
        job_id = submit.json()["id"]
        self.assertEqual(submit.json()["status"], "queued")

        queued = self.ctx.client.get(
            f"/api/v1/jobs/{job_id}",
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(queued.status_code, 200)
        self.assertEqual(queued.json()["status"], "queued")

        service = SkillService(
            self.ctx.session,
            self.ctx.storage,
            MockSkillExecutor(),
            event_service=JobEventService(self.ctx.session),
        )
        asyncio.run(service.execute_job(job_id))

        finished = self.ctx.client.get(
            f"/api/v1/jobs/{job_id}",
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(finished.status_code, 200)
        self.assertEqual(finished.json()["status"], "succeeded")
        self.assertTrue(finished.json()["outputs"])

        events = self.ctx.client.get(
            f"/api/v1/jobs/{job_id}/events",
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(events.status_code, 200)
        event_types = [event["event_type"] for event in events.json()]
        self.assertIn("queued", event_types)
        self.assertIn("running", event_types)
        self.assertIn("succeeded", event_types)

        audit = self.ctx.client.get(
            "/api/v1/audit",
            params={"action": "skill.submit"},
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(audit.status_code, 200)
        self.assertTrue(any(item["job_id"] == job_id for item in audit.json()))

        http_audit = self.ctx.client.get(
            "/api/v1/audit",
            params={"action": "http.post./api/v1/skills"},
            headers=self.ctx.auth_headers(self.admin_token),
        )
        self.assertEqual(http_audit.status_code, 200)
        self.assertTrue(http_audit.json())

        with self.ctx.client.stream(
            "GET",
            f"/api/v1/jobs/{job_id}/events/stream",
            headers=self.ctx.auth_headers(self.operator_token),
        ) as stream:
            self.assertEqual(stream.status_code, 200)
            text = stream.read().decode("utf-8")
        self.assertIn("event: terminal", text)

    def test_platform_api_key_authentication(self) -> None:
        created = self.ctx.client.post(
            "/api/v1/auth/api-keys",
            json={
                "user_id": self.ctx.operator.id,
                "name": "integration-key",
                "scopes": ["jobs:write"],
            },
            headers=self.ctx.auth_headers(self.admin_token),
        )
        self.assertEqual(created.status_code, 201, created.text)
        plaintext_key = created.json()["api_key"]
        self.assertTrue(plaintext_key.startswith("sk-platform-"))

        me = self.ctx.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {plaintext_key}"},
        )
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["username"], "operator")

        revoked = self.ctx.client.delete(
            f"/api/v1/auth/api-keys/{created.json()['id']}",
            headers=self.ctx.auth_headers(self.admin_token),
        )
        self.assertEqual(revoked.status_code, 200)
        revoked_me = self.ctx.client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {plaintext_key}"},
        )
        self.assertEqual(revoked_me.status_code, 401)

    def test_workflow_crud_and_server_admin_only(self) -> None:
        workflow = self.ctx.client.post(
            "/api/v1/workflows",
            json={
                "name": "demo-workflow",
                "description": "demo",
                "workflow": {"nodes": []},
            },
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(workflow.status_code, 201, workflow.text)
        workflow_id = workflow.json()["id"]

        listed = self.ctx.client.get(
            "/api/v1/workflows",
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(any(item["id"] == workflow_id for item in listed.json()))

        deleted = self.ctx.client.delete(
            f"/api/v1/workflows/{workflow_id}",
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(deleted.status_code, 204)

        viewer_server = self.ctx.client.get(
            "/api/v1/servers",
            headers=self.ctx.auth_headers(self.viewer_token),
        )
        self.assertEqual(viewer_server.status_code, 403)

        server = self.ctx.client.post(
            "/api/v1/servers",
            json={
                "name": "local-comfy",
                "base_url": "http://127.0.0.1:8189",
                "credential_ref": "COMFY_API_TOKEN",
                "enabled": True,
            },
            headers=self.ctx.auth_headers(self.admin_token),
        )
        self.assertEqual(server.status_code, 201, server.text)
        self.assertNotIn("token", server.json())

        llm_audit = self.ctx.client.get(
            "/api/v1/audit/llm",
            headers=self.ctx.auth_headers(self.operator_token),
        )
        self.assertEqual(llm_audit.status_code, 200)
        self.assertEqual(llm_audit.json(), [])


if __name__ == "__main__":
    unittest.main()
