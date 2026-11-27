import gzip
import os
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import nibabel as nib
import numpy as np

workspace = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(MRI_WORK_DIR=workspace.name, MRI_DEMO_MODE="1", SECURE_COOKIES="0")
for variable in ("DATABASE_URL", "S3_ENDPOINT", "REDIS_URL"):
    os.environ.pop(variable, None)
if database_url := os.getenv("MRI_TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = database_url

from app.auth import hash_password
from app.db import engine, transaction
from app.main import app
from app.models import Profile, User
from app.worker import run_job


class PlatformWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        command.upgrade(Config("alembic.ini"), "head")
        command.check(Config("alembic.ini"))
        with transaction() as db:
            admin = User(email="admin@example.test", name="Admin", role="admin",
                         password_hash=hash_password("testing-strong-password"))
            db.add(admin)
            db.flush()
            db.add(Profile(user_id=admin.id, details={}))

    @classmethod
    def tearDownClass(cls):
        engine.dispose()
        workspace.cleanup()

    def setUp(self):
        self.headers = {"X-MRI-Request": "1"}

    def register(self, client, role, username):
        body = {"name": username, "role": role, "email": username + "@example.test", "password": "testing-strong-password"}
        response = client.post("/api/auth/register", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        return response.json()

    def call(self, client, method, route, *, expect=200, **kwargs):
        headers = {**self.headers, **kwargs.pop("headers", {})}
        response = client.request(method, "/api" + route, headers=headers, **kwargs)
        self.assertEqual(response.status_code, expect, response.text if "application/json" in response.headers.get("content-type", "") else "")
        if expect == 204:
            return None
        if "application/json" in response.headers.get("content-type", ""):
            return response.json()
        return response.content

    def test_consent_mri_jobs_cognition_report_chat_and_admin(self):
        with TestClient(app, base_url="http://testserver") as client, TestClient(app) as psychologist, \
                TestClient(app) as next_psychologist, TestClient(app) as admin, TestClient(app) as stranger:
            owner = self.register(client, "client", "Client")
            first = self.register(psychologist, "psychologist", "Psych")
            second = self.register(next_psychologist, "psychologist", "Next")
            self.register(stranger, "client", "Stranger")
            self.call(admin, "POST", "/auth/login", json={"email": "admin@example.test", "password": "testing-strong-password"})
            self.call(client, "PATCH", "/me", json={"name": "Client", "birth_date": "1991-06-22"})
            self.call(psychologist, "PATCH", "/me", json={"name": "Psych", "specialization": "Нейропсихология", "organizations": ["Study Lab"]})
            self.call(next_psychologist, "PATCH", "/me", json={"name": "Next", "organizations": ["Study Lab"]})
            self.assertEqual(self.call(client, "GET", "/psychologists?q=Psych")[0]["id"], first["id"])

            local = Path(workspace.name) / "synthetic.nii"
            nib.save(nib.Nifti1Image(np.arange(32**3, dtype=np.float32).reshape((32, 32, 32)), np.eye(4)), local)
            upload_headers = {"Content-Type": "application/octet-stream"}
            self.call(client, "POST", "/mri/studies?filename=bad.nii.gz", headers=upload_headers, content=b"invalid", expect=422)
            self.call(client, "POST", "/mri/studies?filename=truncated.nii", headers=upload_headers,
                      content=local.read_bytes()[:-1000], expect=422)
            payload = gzip.compress(local.read_bytes())
            study = self.call(client, "POST", "/mri/studies?filename=synthetic.nii.gz", headers=upload_headers,
                              content=payload, expect=201)
            scan = "/mri/studies/" + study["id"]
            for peer in (psychologist, next_psychologist, admin, stranger):
                self.call(peer, "GET", scan + "/file", expect=404)
            self.assertEqual(self.call(client, "GET", scan + "/file"), payload)

            allowed = ["profile", "mri", "tests", "reports", "chat"]
            grant = self.call(client, "POST", "/grants", json={"psychologist_id": first["id"], "permissions": allowed}, expect=201)
            gid = "/grants/" + grant["id"]
            self.assertEqual(self.call(psychologist, "GET", gid + "/client")["details"]["birth_date"], "1991-06-22")
            self.call(client, "POST", gid + "/transfers", json={"items": [{"kind": "study", "id": study["id"]}]}, expect=201)
            self.assertEqual(self.call(psychologist, "GET", scan + "/file"), payload)
            self.call(next_psychologist, "GET", scan + "/file", expect=404)
            self.call(client, "POST", scan + "/jobs", json={"methods": ["demo"]}, expect=403)
            self.call(psychologist, "POST", scan + "/jobs", json={"methods": ["unknown"]}, expect=422)
            job = self.call(psychologist, "POST", scan + "/jobs", json={"methods": ["demo"]}, expect=202)
            self.call(psychologist, "POST", scan + "/jobs", json={"methods": ["demo"]}, expect=409)
            self.assertEqual(self.call(client, "GET", scan + "/jobs")[0]["status"], "queued")
            run_job(job["id"])
            run_job(job["id"])
            self.assertEqual(self.call(client, "GET", scan + "/jobs")[0]["status"], "completed")
            result = self.call(client, "GET", "/mri/results")[0]
            self.assertEqual(result["metrics"]["shape"], [32, 32, 32])
            file_url = "/mri/results/" + result["id"] + "/files/" + result["files"][0]
            self.assertEqual(self.call(psychologist, "GET", file_url), payload)
            self.call(admin, "GET", file_url, expect=404)

            assignment = self.call(psychologist, "POST", gid + "/assignments", json={"codes": ["reaction", "flanker"]}, expect=201)
            task_id = "/assignment-tests/" + assignment["tests"][0]["id"]
            task = self.call(client, "GET", task_id)
            self.assertTrue(all("key" not in row for row in task["trials"]))
            self.call(stranger, "GET", task_id, expect=404)
            self.call(client, "POST", task_id + "/submit", json={"answers": [{"reaction_ms": 234, "key": "space"}]}, expect=422)
            answers = {"answers": [{"reaction_ms": 234, "key": "space"} for _ in task["trials"]]}
            cognitive = self.call(client, "POST", task_id + "/submit", json=answers)
            self.assertEqual(cognitive["metrics"]["mean_reaction_ms"], 234)
            self.assertEqual(cognitive["metrics"]["accuracy"], 1)
            self.assertEqual(self.call(client, "POST", task_id + "/submit", json=answers)["id"], cognitive["id"])
            self.assertEqual(len(self.call(psychologist, "GET", "/test-results/" + cognitive["id"])["answers"]), 12)

            report = self.call(psychologist, "POST", gid + "/reports", expect=201,
                               json={"title": "Исследование", "content": "Отчёт", "processing_results": [result["id"]], "test_results": [cognitive["id"]]})
            report_url = "/reports/" + report["id"]
            self.call(client, "GET", report_url, expect=404)
            self.call(psychologist, "PATCH", report_url, json={"title": "Отредактирован", "content": "Отчёт",
                      "processing_results": [result["id"]], "test_results": [cognitive["id"]]})
            published = self.call(psychologist, "POST", report_url + "/publish", json={})
            self.assertEqual(self.call(client, "GET", report_url)["title"], "Отредактирован")
            self.assertIsNotNone(published["published_at"])

            with client.websocket_connect("/api/events/live", headers={"Origin": "http://testserver"}) as ws:
                self.assertEqual(ws.receive_json(), {"type": "refresh"})
                self.call(psychologist, "POST", gid + "/messages", json={"content": "Здравствуйте!"}, expect=201)
                self.assertEqual(ws.receive_json(), {"type": "refresh"})
            self.assertEqual(len(self.call(client, "GET", gid + "/messages")), 1)
            self.call(client, "DELETE", gid, expect=204)
            for path in (scan + "/file", file_url, gid + "/messages", report_url, gid + "/client"):
                self.call(psychologist, "GET", path, expect=404)
            self.assertEqual(len(self.call(client, "GET", gid + "/messages")), 1)

            next_grant = self.call(client, "POST", "/grants", json={"psychologist_id": second["id"], "permissions": allowed}, expect=201)
            next_url = "/grants/" + next_grant["id"]
            self.call(next_psychologist, "GET", report_url, expect=404)
            self.call(client, "POST", next_url + "/transfers", json={"items": [{"kind": "report", "id": report["id"]},
                      {"kind": "test_result", "id": cognitive["id"]}]}, expect=201)
            self.assertEqual(self.call(next_psychologist, "GET", report_url)["processing_results"], [])
            self.assertEqual(self.call(next_psychologist, "GET", "/test-results/" + cognitive["id"])["id"], cognitive["id"])
            self.call(next_psychologist, "GET", file_url, expect=404)
            self.assertEqual(self.call(next_psychologist, "GET", next_url + "/messages"), [])
            self.call(client, "PATCH", next_url, json={"permissions": ["chat"]})
            self.call(next_psychologist, "GET", report_url, expect=404)
            self.call(next_psychologist, "DELETE", next_url, expect=204)

            client_history = self.call(client, "GET", "/history")
            client_actions = {event["action"] for event in client_history}
            self.assertIn("mri.uploaded", client_actions)
            self.assertIn("tests.completed", client_actions)
            self.assertNotIn("tests.assigned", client_actions)
            timestamps = [event["created_at"] for event in client_history]
            self.assertEqual(timestamps, sorted(timestamps, reverse=True))

            psychologist_actions = {event["action"] for event in self.call(psychologist, "GET", "/history")}
            self.assertIn("tests.assigned", psychologist_actions)
            self.assertNotIn("mri.uploaded", psychologist_actions)

            status = self.call(admin, "GET", "/admin/status")
            self.assertEqual(status["queue"]["completed"], 1)
            self.assertEqual(status["components"]["database"], "ok")
            self.call(admin, "GET", "/admin/events")
            self.call(psychologist, "GET", "/admin/users", expect=403)
            self.call(admin, "PATCH", "/admin/users/" + owner["id"], json={"active": False})
            self.call(client, "GET", "/me", expect=401)
            self.assertEqual(client.post("/api/auth/logout").status_code, 403)


if __name__ == "__main__":
    unittest.main()

