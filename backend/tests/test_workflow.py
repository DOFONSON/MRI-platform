import base64
import gzip
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import nibabel as nib
import numpy as np
from PIL import Image

workspace = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(MRI_WORK_DIR=workspace.name, MRI_DEMO_MODE="1", SECURE_COOKIES="0")
for variable in ("DATABASE_URL", "S3_ENDPOINT", "REDIS_URL"):
    os.environ.pop(variable, None)
if database_url := os.getenv("MRI_TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = database_url

from app import methods, remote
from app.auth import hash_password
from app.db import engine, transaction
from app.main import app
from app.models import AccessGrant, Assignment, Profile, Report, Study, User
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

    def test_demo_study_exposes_all_methods_and_marks_published_report(self):
        archive_path = os.getenv("MRI_TEST_DEMO_ARCHIVE")
        if not archive_path:
            archive_path = Path(workspace.name) / "demo-fixture.zip"
            scan = gzip.compress(nib.Nifti1Image(np.ones((4, 4, 4), dtype=np.uint8), np.eye(4)).to_bytes())
            steps = {code: {"status": "completed", "metrics": {}, "files": []} for code in methods.CATALOG if code != "demo"}
            steps["synthstrip"]["files"] = ["synthstrip/brain-mask.nii.gz"]
            steps["visual"]["metrics"] = {"mta_right": 0}
            steps["neurofm"]["metrics"] = {"brain_age_years": 49.998966217}
            with ZipFile(archive_path, "w") as archive:
                archive.writestr("scan.nii.gz", scan)
                archive.writestr("synthstrip/brain-mask.nii.gz", scan)
                archive.writestr("summary.json", json.dumps({"completed": True, "steps": steps}))
        with (
            patch.dict(os.environ, MRI_DEMO_ARCHIVE=str(archive_path)),
            TestClient(app) as client, TestClient(app) as psychologist, ZipFile(archive_path) as archive,
        ):
            expected = json.loads(archive.read("summary.json"))["steps"]
            self.register(client, "client", "DemoClient")
            specialist = self.register(psychologist, "psychologist", "DemoOperator")
            grant = self.call(client, "POST", "/grants", expect=201,
                              json={"psychologist_id": specialist["id"], "permissions": ["mri", "reports"]})
            path = "/mri/demo/" + grant["id"]
            self.call(client, "POST", path, expect=403, json={})
            with patch.dict(os.environ, MRI_DEMO_MODE="0"):
                self.call(psychologist, "POST", path, expect=404, json={})
            with patch.dict(os.environ, MRI_DEMO_ARCHIVE=str(Path(workspace.name) / "missing.zip")):
                self.call(psychologist, "POST", path, expect=503, json={})
            study = self.call(psychologist, "POST", path, expect=201, json={})
            self.assertTrue(study["info"]["demo"])
            self.assertEqual(study["info"]["demo_source"], "colab")
            self.assertEqual(self.call(psychologist, "POST", path, expect=201, json={})["id"], study["id"])
            scan = "/mri/studies/" + study["id"]
            job, = self.call(client, "GET", scan + "/jobs")
            self.assertEqual(job["status"], "completed")
            self.assertEqual(len(job["steps"]), 7)
            self.call(psychologist, "POST", scan + "/jobs", expect=422, json={"methods": ["demo"]})
            results = {result["method"]: result for result in self.call(client, "GET", "/mri/results")}
            self.assertEqual(set(results), set(methods.CATALOG) - {"demo"})
            scoped = {"grant_id": grant["id"], "study_id": study["id"]}
            self.assertEqual(self.call(psychologist, "GET", "/mri/results", params=scoped),
                             self.call(client, "GET", "/mri/results"))
            self.assertEqual(self.call(psychologist, "GET", "/mri/results", params={**scoped, "study_id": "missing"}), [])
            self.assertTrue(all(row["metrics"]["demo"] and row["job_id"] == job["id"] for row in results.values()))
            self.assertEqual(self.call(client, "GET", scan + "/file"), archive.read("scan.nii.gz"))
            for code, result in results.items():
                self.assertEqual(result["metrics"], {**expected[code]["metrics"], "demo": True, "demo_source": "colab"})
                self.assertEqual(result["files"], sorted(Path(member).name for member in expected[code]["files"]))
                for member in expected[code]["files"]:
                    file_path = f'/mri/results/{result["id"]}/files/{Path(member).name}'
                    self.assertEqual(self.call(client, "GET", file_path), archive.read(member))
            data = {"title": "Пример отчёта", "content": "Синтетическое исследование",
                    "processing_results": [row["id"] for row in results.values()], "test_results": []}
            report = self.call(psychologist, "POST", "/grants/" + grant["id"] + "/reports", expect=201, json=data)
            self.assertTrue(report["demo"])
            self.call(psychologist, "POST", f'/reports/{report["id"]}/publish', json={})
            self.assertTrue(self.call(client, "GET", "/reports")[0]["demo"])
            selected = [results["neurofm"], results["synthstrip"]]
            notes = {selected[0]["id"]: "Интерпретация NeuroFM-S", selected[1]["id"]: "Интерпретация SynthStrip"}
            section = {"kind": "mri", "study_id": study["id"], "result_ids": list(notes), "result_interpretations": notes}
            report_path = "/grants/" + grant["id"] + "/reports"
            self.call(psychologist, "POST", report_path, expect=422, json={
                "title": "Неполная интерпретация",
                "document": {"sections": [{**section, "result_interpretations": {selected[0]["id"]: notes[selected[0]["id"]]}}]},
            })
            draft = self.call(psychologist, "POST", "/grants/" + grant["id"] + "/reports", expect=201, json={
                "title": "Выбранные результаты", "document": {"sections": [section]},
            })
            self.assertEqual(draft["processing_results"], list(notes))
            self.assertEqual(draft["document"]["sections"][0]["mri_results"], selected)
            self.assertEqual(draft["document"]["sections"][0]["result_interpretations"], notes)

    def test_psychologist_study_pages_and_created_periods(self):
        with TestClient(app) as client, TestClient(app) as psychologist:
            owner = self.register(client, "client", "ListClient")
            specialist = self.register(psychologist, "psychologist", "ListOperator")
            grant = self.call(client, "POST", "/grants", expect=201,
                              json={"psychologist_id": specialist["id"], "permissions": ["mri", "reports", "tests"]})
            query = {"grant_id": grant["id"]}
            start = datetime(2026, 12, 1, 21)
            end = start + timedelta(days=1)
            inside = end - timedelta(microseconds=1)
            with transaction() as db:
                db.get(AccessGrant, grant["id"]).created_at = start
                db.add_all(Study(client_id=owner["id"], name=str(i), file_key=f"scan-{i}.nii.gz", info={},
                                 created_at=inside) for i in range(10))
                for moment in (start - timedelta(microseconds=1), start, inside, end):
                    db.add(Report(grant_id=grant["id"], title=str(moment), content="Test", created_at=moment))
                    db.add(Assignment(grant_id=grant["id"], created_at=moment))

            first = self.call(psychologist, "GET", "/mri/studies", params={**query, "take": 7})
            last = self.call(psychologist, "GET", "/mri/studies", params={**query, "take": 3, "before": first["next_cursor"]})
            ids = [row["id"] for row in first["items"] + last["items"]]
            self.assertEqual((len(first["items"]), len(last["items"]), last["next_cursor"]), (7, 3, None))
            self.assertEqual(ids, sorted(set(ids), reverse=True))
            self.call(psychologist, "GET", "/mri/studies", expect=422, params={**query, "take": 3, "before": "invalid"})

            period = {**query, "created_from": "2026-12-02T00:00:00+03:00", "created_before": "2026-12-03T00:00:00+03:00"}
            reports = self.call(psychologist, "GET", "/reports", params={**period, "take": 1})
            remaining = self.call(psychologist, "GET", "/reports", params={**period, "take": 1, "before": reports["next_cursor"]})
            self.assertIsNone(remaining["next_cursor"])
            self.assertEqual([row["title"] for row in reports["items"] + remaining["items"]], [str(inside), str(start)])
            assignments = self.call(psychologist, "GET", "/assignments", params=period)
            self.assertEqual([row["created_at"] for row in assignments], ["2026-12-02T20:59:59.999Z", "2026-12-01T21:00:00.000Z"])
            self.call(psychologist, "GET", "/assignments", expect=422, params={**query, "created_from": "2026-12-02"})

    def test_memory_and_rule_switching_results(self):
        with TestClient(app) as client, TestClient(app) as psychologist:
            self.register(client, "client", "TasksClient")
            specialist = self.register(psychologist, "psychologist", "TasksOperator")
            grant = self.call(client, "POST", "/grants", expect=201,
                              json={"psychologist_id": specialist["id"], "permissions": ["tests", "reports"]})
            uri = "/grants/" + grant["id"]
            assigned = self.call(psychologist, "POST", uri + "/assignments", expect=201,
                                 json={"codes": ["reaction", "flanker", "stroop", "nback", "switching"]})
            self.assertEqual(len(assigned["tests"]), 5)
            memory_path, switch_path = ["/assignment-tests/" + item["id"] for item in assigned["tests"][-2:]]
            memory = self.call(client, "GET", memory_path)["trials"]
            self.assertEqual(len(memory), 42)
            self.assertTrue(all("key" not in trial and "condition" not in trial for trial in memory))
            self.assertTrue(all(trial.get("seed") for trial in memory[:2]))
            answers = [{"key": None, "reaction_ms": 2200}] * 2
            foil = next(i for i in range(2, len(memory)) if memory[i]["label"] != memory[i - 2]["label"])
            target = next(i for i in range(2, len(memory)) if memory[i]["label"] == memory[i - 2]["label"])
            for i in range(2, len(memory)):
                answers.append({"key": "match" if i == foil or memory[i]["label"] == memory[i - 2]["label"] else "different",
                                "reaction_ms": 2200 if i == target else 460})
            result = self.call(client, "POST", memory_path + "/submit", json={"answers": answers})
            self.assertEqual(result["metrics"]["trials"], 40)
            self.assertEqual(result["metrics"]["omissions"], 1)
            self.assertEqual(result["metrics"]["memory"], {"targets": 12, "hits": 11, "foils": 28,
                                                            "correct_rejections": 27, "false_alarms": 1})
            detail = self.call(psychologist, "GET", "/test-results/" + result["id"])
            self.assertEqual(detail["answers"][0]["trial"], 3)

            switches = self.call(client, "GET", switch_path)["trials"]
            answers = []
            for index, trial in enumerate(switches):
                digit = int(trial["label"])
                left = digit % 2 == 0 if trial["cue"] == "parity" else digit < 5
                changed = index > 0 and trial["cue"] != switches[index - 1]["cue"]
                answers.append({"key": "left" if left else "right", "reaction_ms": 700 if changed else 500})
            result = self.call(client, "POST", switch_path + "/submit", json={"answers": answers})
            self.assertEqual(result["metrics"]["switching"], {"repeat": {"correct": 20, "total": 20, "median_ms": 500},
                                                               "switch": {"correct": 20, "total": 20, "median_ms": 700},
                                                               "cost_ms": 200})
            report = self.call(psychologist, "POST", uri + "/reports", expect=201, json={"title": "Смена правил",
                               "document": {"sections": [{"kind": "test", "test_id": result["id"], "interpretation": "Описание"}]}})
            self.assertEqual(report["document"]["sections"][0]["title"], "Переключение правил")
            self.assertTrue(self.call(psychologist, "GET", f"/reports/{report['id']}/pdf").startswith(b"%PDF-"))

    def test_chat_attachments_preview_download_and_permissions(self):
        with TestClient(app) as client, TestClient(app) as psychologist, TestClient(app) as stranger:
            self.register(client, "client", "FilesClient")
            specialist = self.register(psychologist, "psychologist", "FilesOperator")
            self.register(stranger, "client", "FilesStranger")
            grant = self.call(client, "POST", "/grants", expect=201,
                              json={"psychologist_id": specialist["id"], "permissions": ["chat"]})
            uri = "/grants/" + grant["id"]
            thread = uri + "/messages"
            upload = thread + "/attachments"
            preceding = self.call(client, "POST", thread, expect=201, json={"content": "Текст"})
            self.assertEqual(preceding["attachments"], [])
            picture = BytesIO()
            Image.new("RGB", (20, 10), (15, 20, 120)).save(picture, format="PNG")
            original = picture.getvalue()
            document = b"<svg xmlns='http://www.w3.org/2000/svg'/>"
            files = [("files", ("пейзаж.png", original, "image/png")), ("files", ("sheet.svg", document, "image/svg+xml"))]
            row = self.call(psychologist, "POST", upload, expect=201, files=files)
            self.assertEqual(row["content"], "")
            self.assertEqual(self.call(client, "GET", thread), [preceding, row])
            self.assertEqual([attachment["preview"] for attachment in row["attachments"]], [True, False])
            image_url, file_url = [thread + "/" + row["id"] + "/attachments/" + item["id"] for item in row["attachments"]]
            self.assertEqual(self.call(client, "GET", image_url), original)
            jpeg = self.call(client, "GET", image_url, params={"preview": "true"})
            with Image.open(BytesIO(jpeg)) as image:
                self.assertEqual((image.format, image.size), ("JPEG", (20, 10)))
            response = client.get("/api" + file_url)
            self.assertEqual(response.headers["content-type"], "application/octet-stream")
            self.assertIn("attachment;", response.headers["content-disposition"])
            self.assertEqual(response.content, document)
            self.call(client, "GET", file_url, expect=404, params={"preview": "true"})
            self.call(stranger, "GET", image_url, expect=404)
            self.call(stranger, "POST", upload, expect=404, files=files)
            self.call(client, "POST", upload, expect=422, files=[("files", ("empty.txt", b"", "text/plain"))])
            self.call(client, "DELETE", uri, expect=204)
            self.call(psychologist, "GET", image_url, expect=404)
            self.assertEqual(self.call(client, "GET", image_url), original)

    def test_configured_analysis_methods_pass_prepared_images_to_the_correct_tools(self):
        enabled = "synthseg,bet,synthstrip,fast,neurofm,freesurfer,visual"
        scan = Path(workspace.name) / "workflow-scan.nii.gz"
        nib.save(nib.Nifti1Image(np.full((4, 4, 4), 0.25, dtype=np.float32), np.eye(4)), scan)
        invoked = []
        scores = {"gca": 1, "mta_left": 1, "mta_right": 2, "erica_left": 0, "erica_right": 1}

        def run_fixture(code, args, out):
            invoked.append(code)
            if code == "synthseg":
                shutil.copyfile(scan, args[3])
                args[5].write_text("subject,total intracranial,left region\ntest,64,16\n", encoding="utf-8")
            if code == "bet":
                nib.save(nib.Nifti1Image(np.full((4, 4, 4), 0.5, dtype=np.float32), np.eye(4)), args[1])
            if code == "synthstrip":
                nib.save(nib.Nifti1Image(np.full((4, 4, 4), 0.75, dtype=np.float32), np.eye(4)), args[3])
                shutil.copyfile(scan, args[5])
            if code == "fast":
                self.assertEqual(nib.load(args[-1]).get_fdata()[0, 0, 0], 0.5)
                for index in range(3):
                    shutil.copyfile(scan, out / f"tissue_pve_{index}.nii.gz")
            if code == "neurofm":
                self.assertEqual(nib.load(args[0]).get_fdata()[0, 0, 0], 0.75)
                args[1].write_text('{"brain_age_years": 42}', encoding="utf-8")
            if code == "freesurfer":
                for name in methods.REGISTERED_FILES:
                    shutil.copyfile(scan, args[1] / name)
            if code == "visual":
                self.assertEqual(sorted(file.name for file in args[0].iterdir()), sorted(methods.REGISTERED_FILES))
                args[1].write_text(json.dumps(scores), encoding="utf-8")

        self.assertEqual(methods.plan(["neurofm"], {"bet", "neurofm"}), ["bet", "neurofm"])
        token_file = Path(workspace.name) / "worker.token"
        token = "integration-test-token-" * 3
        token_file.write_text(token, encoding="ascii")
        service_path = Path(__file__).resolve().parents[2] / "compute/app/service.py"
        spec = importlib.util.spec_from_file_location("app.compute_service_test", service_path)
        compute = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compute)
        with patch.dict(os.environ, MRI_ENABLED_METHODS=enabled, MRI_REMOTE_TOKEN_FILE=str(token_file)), \
                patch.object(methods, "run", side_effect=run_fixture), patch.object(remote, "REMOTE_URL", "http://testserver"), \
                patch.object(remote, "POLL_INTERVAL", 0.05), TestClient(compute.app) as compute_client, \
                patch.object(remote, "client", side_effect=lambda: nullcontext(compute_client)), \
                TestClient(app) as client, TestClient(app) as psychologist:
            self.assertEqual(compute_client.get("/v1/health").status_code, 401)
            compute_client.headers["Authorization"] = f"Bearer {token}"
            self.assertEqual(compute_client.get("/v1/health").json()["methods"], sorted(enabled.split(",")))
            self.register(client, "client", "AnalysisClient")
            specialist = self.register(psychologist, "psychologist", "AnalysisOperator")
            self.call(client, "POST", "/grants", expect=201,
                      json={"psychologist_id": specialist["id"], "permissions": ["mri"]})
            study = self.call(client, "POST", "/mri/studies?filename=workflow-scan.nii.gz", expect=201,
                              headers={"Content-Type": "application/octet-stream"}, content=scan.read_bytes())
            catalog = {row["code"]: row for row in self.call(psychologist, "GET", "/mri/methods")}
            self.assertEqual(catalog["fast"]["dependencies"], ["bet"])
            self.assertEqual(catalog["neurofm"]["dependencies"], ["synthstrip"])
            self.assertEqual(catalog["visual"]["dependencies"], ["freesurfer"])
            path = f'/mri/studies/{study["id"]}/jobs'
            job = self.call(psychologist, "POST", path, expect=202,
                            json={"methods": ["synthseg", "fast", "neurofm", "visual"]})
            self.assertEqual([step["method"] for step in job["steps"]], enabled.split(","))
            run_job(job["id"])
            self.assertEqual(invoked, enabled.split(","))
            completed = self.call(client, "GET", path)[0]
            self.assertEqual(completed["status"], "completed", completed["steps"])
            results = {result["method"]: result for result in self.call(client, "GET", "/mri/results")}
            self.assertEqual(results["visual"]["metrics"], scores)
            self.assertEqual(results["fast"]["metrics"]["volumes_mm3"]["white"], 16)
            self.assertEqual(results["synthstrip"]["files"], ["brain-mask.nii.gz", "brain.nii.gz"])
            self.assertEqual(results["freesurfer"]["metrics"]["registration_space"], "MNI305")

    def test_consent_mri_jobs_cognition_report_chat_and_admin(self):
        with TestClient(app, base_url="http://testserver") as client, TestClient(app) as psychologist, \
                TestClient(app) as next_psychologist, TestClient(app) as admin, TestClient(app) as stranger:
            owner = self.register(client, "client", "Client")
            first = self.register(psychologist, "psychologist", "Psych")
            second = self.register(next_psychologist, "psychologist", "Next")
            self.register(stranger, "client", "Stranger")
            self.call(admin, "POST", "/auth/login", json={"email": "admin@example.test", "password": "testing-strong-password"})
            completed_before = self.call(admin, "GET", "/admin/status")["queue"].get("completed", 0)
            self.call(client, "PATCH", "/me", json={"name": "Client", "birth_date": "1991-06-22",
                                                  "surname": "  Иванов ", "patronymic": "Петрович"})
            self.assertEqual(self.call(client, "GET", "/me")["details"]["surname"], "Иванов")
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
            details = self.call(psychologist, "GET", gid + "/client")["details"]
            self.assertEqual(details["birth_date"], "1991-06-22")
            self.assertEqual((details["surname"], details["patronymic"]), ("Иванов", "Петрович"))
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

            specialist = self.call(psychologist, "PATCH", "/me", json={
                "name": "Анна", "surname": "Иванова", "patronymic": "Сергеевна",
                "specialization": "Нейропсихология", "organizations": ["Учебная лаборатория"],
            })
            self.assertEqual(specialist["details"]["patronymic"], "Сергеевна")
            jpeg = BytesIO()
            Image.new("RGB", (48, 32), (35, 40, 100)).save(jpeg, format="JPEG")
            image = {"data": "data:image/jpeg;base64," + base64.b64encode(jpeg.getvalue()).decode(),
                     "caption": "Аксиальный срез", "result_id": result["id"], "filename": result["files"][0]}
            mri_block = {"kind": "mri", "study_id": study["id"], "result_ids": [result["id"]],
                         "result_interpretations": {result["id"]: "Демонстрационная интерпретация МРТ."}, "images": [image]}
            test_block = {"kind": "test", "test_id": cognitive["id"], "interpretation": "Описание результата задания."}
            structured = {"title": "Структурированный отчёт",
                          "document": {"introduction": "Введение", "sections": [mri_block, test_block], "conclusion": "Заключение"}}
            self.call(psychologist, "POST", gid + "/reports", expect=422, json={**structured,
                      "document": {**structured["document"], "sections": [{**mri_block, "result_interpretations": {result["id"]: " "}}]}})
            self.call(psychologist, "POST", gid + "/reports", expect=404, json={**structured,
                      "document": {**structured["document"], "sections": [{**mri_block, "images": [{**image, "filename": "other.nii.gz"}]}]}})
            draft = self.call(psychologist, "POST", gid + "/reports", expect=201, json=structured)
            structured_url = "/reports/" + draft["id"]
            self.assertEqual([section["kind"] for section in draft["document"]["sections"]], ["mri", "test"])
            self.assertEqual(draft["processing_results"], [result["id"]])
            self.assertEqual(draft["test_results"], [cognitive["id"]])
            self.assertIsNone(draft["author"])
            self.call(client, "GET", structured_url + "/pdf", expect=404)
            updated = self.call(psychologist, "PATCH", structured_url, json=structured)
            self.assertTrue(updated["document"]["sections"][0]["images"][0]["data"].startswith("data:image/jpeg;base64,"))
            self.call(psychologist, "POST", structured_url + "/publish", json={})
            saved = self.call(client, "GET", structured_url)
            self.assertEqual(saved["author"], {"full_name": "Иванова Анна Сергеевна",
                             "specialization": "Нейропсихология", "organizations": ["Учебная лаборатория"]})
            self.assertNotIn("document", self.call(client, "GET", "/reports")[0])
            response = client.get("/api" + structured_url + "/pdf")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["content-type"], "application/pdf")
            self.assertIn("attachment", response.headers["content-disposition"])
            self.assertTrue(response.content.startswith(b"%PDF-"))
            self.assertIn(b"/Subtype /Image", response.content)
            self.call(stranger, "GET", structured_url + "/pdf", expect=404)
            self.call(psychologist, "PATCH", "/me", json={"name": "Анна", "surname": "Петрова"})
            self.assertEqual(self.call(client, "GET", structured_url)["author"], saved["author"])

            with client.websocket_connect("/api/events/live", headers={"Origin": "http://testserver"}) as ws:
                self.assertEqual(ws.receive_json(), {"type": "refresh"})
                self.call(psychologist, "POST", gid + "/messages", json={"content": "Здравствуйте!"}, expect=201)
                self.assertEqual(ws.receive_json(), {"type": "refresh"})
            self.assertEqual(len(self.call(client, "GET", gid + "/messages")), 1)
            self.call(client, "DELETE", gid, expect=204)
            self.call(psychologist, "GET", structured_url + "/pdf", expect=404)
            self.call(client, "GET", structured_url + "/pdf")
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
            self.assertEqual(status["queue"]["completed"], completed_before + 1)
            self.assertEqual(status["components"]["database"], "ok")
            self.call(admin, "GET", "/admin/events")
            self.call(psychologist, "GET", "/admin/users", expect=403)
            self.call(admin, "PATCH", "/admin/users/" + owner["id"], json={"active": False})
            self.call(client, "GET", "/me", expect=401)
            self.assertEqual(client.post("/api/auth/logout").status_code, 403)


if __name__ == "__main__":
    unittest.main()

