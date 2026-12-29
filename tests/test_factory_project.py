import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import factory_project
import studio_api


class Projects(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.root = self.home / "work"
        self.root.mkdir()
        self.w = studio_api.Workspace(self.root, self.home)
        self.goal = "نظام مدرسة فيه طلاب ومدرسين وحضور وامتحانات وتقارير وصلاحيات"

    def test_plan_is_regenerated_and_package_is_portable(self):
        data = {"goal": self.goal}
        plan = self.w.request("factory.records.plan", data)
        self.assertEqual(len(plan["board"]["tasks"]), 15)
        self.assertFalse((self.root / ".agentc" / "factory").exists())
        with self.assertRaises(ValueError):
            self.w.request("factory.records.build", {**data, "id": "changed"})
        result = self.w.request("factory.records.build", {**data, "id": plan["id"], "schema": {}})
        out = Path(result["folder"])
        self.assertEqual(base64.b64decode(result["bundle"]), (out / "project.zip").read_bytes())
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(result["bundle"]))) as z:
            self.assertNotIn("data.sqlite3", z.namelist())
            self.assertEqual(json.loads(z.read("schema.json")), plan["schema"])
            z.extractall(self.home / "extracted")
        for command in (["sha256sum", "-c", "SHA256SUMS"], [sys.executable, "-I", "-B", "check.py"]):
            subprocess.run(command, check=True, cwd=self.home / "extracted", capture_output=True)

    def test_custom_app_rebuild_preserves_user_database_and_excludes_it(self):
        payload = (ROOT / "examples" / "factory-domain.json").read_text()
        plan, source = factory_project.prepare("ورشة", payload)
        result = factory_project.build(self.root, plan, source)
        folder = Path(result["folder"])
        (folder / "data.sqlite3").write_bytes(b"keep this file private")
        (folder / "app.js").write_text("broken")
        (folder / "table-repairs.sql").write_text("broken")
        repaired = factory_project.build(self.root, plan, source)
        states = {item["task"]: item["status"] for item in repaired["events"]}
        self.assertEqual(states["repairs-build"], "repaired")
        self.assertEqual(states["devices-build"], "resumed")
        self.assertEqual((folder / "data.sqlite3").read_bytes(), b"keep this file private")
        self.assertEqual((folder / "app.js").read_text(), source["app.js"])
        with zipfile.ZipFile(folder / "project.zip") as z:
            self.assertNotIn("data.sqlite3", z.namelist())

    def test_generated_checks_gate_delivery(self):
        plan, source = factory_project.prepare(self.goal)
        with patch.object(factory_project, "_checks", side_effect=ValueError("QA")):
            with self.assertRaisesRegex(ValueError, "QA"):
                factory_project.build(self.root, plan, source)
        self.assertFalse(any(self.root.rglob("project.zip")))

    @patch("factory_model._request")
    def test_model_validation_bounded_retry(self, request):
        from factory_model import generate_domain
        sample = (ROOT / "examples" / "factory-domain.json").read_text()
        request.side_effect = ['{"command":"forbidden"}', sample]
        result = generate_domain("demo", "ورشة")
        self.assertEqual(result["entities"][0]["id"], "devices")
        self.assertEqual(request.call_count, 2)
        self.assertNotIn("forbidden", request.call_args.args[2])
        request.reset_mock()
        request.side_effect = ["bad", "bad"]
        with self.assertRaises(ValueError):
            generate_domain("demo", "ورشة")
        self.assertEqual(request.call_count, 2)
