from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import factory
import factory_delivery
import factory_mcp


class Delivery(unittest.TestCase):
    def setUp(self):
        assets = factory.sources()
        self.plan = factory.plan_goal("متجر ودفع ولوحة ومواعيد ومهام ومصاريف وعملاء <script>bad</script>", assets)
        recipes = json.loads(assets["skills.json"])
        self.models = {}
        self.pins = {"form_schema": "0" * 64}
        for feature in self.plan["board"]["features"]:
            name = feature["id"]
            model = {"id": name, **recipes[name]}
            if "fields" in model:
                model["fields"] = factory_mcp.compile_fields(model["fields"])
            self.models[name] = model
            self.pins["local-" + name] = "1" * 64
        states = {"Planner": "installed", "Developer": "built", "Reviewer": "passed"}
        self.events = [{"task": t["id"], "status": states[t["role"]]}
                       for t in self.plan["board"]["tasks"]]

    def deliver(self):
        return factory_delivery.extra_files(self.plan, self.models, self.events, self.pins)

    def test_documents_cover_ordered_models_and_are_scoped(self):
        files = self.deliver()
        self.assertEqual(set(files), {"README.md", "QA_REPORT.md", "USER_GUIDE.md", "DEPLOYMENT.md",
                                      "ARCHITECTURE.md", "DATA_MODEL.json"})
        self.assertNotIn("<script>", "".join(files.values()))
        for model in self.models.values():
            self.assertIn(model["title"], files["USER_GUIDE.md"])
            self.assertIn(model["id"] + "-review", files["QA_REPORT.md"])
        self.assertIn("تأكيد تجريبي بدون دفع", files["USER_GUIDE.md"])
        self.assertIn("node test.cjs", files["QA_REPORT.md"])
        records = json.loads(files["DATA_MODEL.json"])
        self.assertEqual(records["storageKey"], "agentc-" + self.plan["id"])
        self.assertEqual(records["models"], list(self.models.values()))
        self.models = dict(reversed(list(self.models.items())))
        self.assertEqual(files, self.deliver())

    def test_retry_and_resume_evidence(self):
        self.events[1]["status"] = "repaired"
        self.events[4]["status"] = "resumed"
        self.events.insert(2, {"task": self.events[2]["task"], "status": "rebuild"})
        self.events.insert(1, {"task": self.events[1]["task"], "status": "retry"})
        report = self.deliver()["QA_REPORT.md"]
        self.assertIn("إصلاح نموذج", report)
        self.assertIn("إعادة استخدام نموذج مطابق", report)
        self.events.insert(1, self.events[1])
        with self.assertRaises(ValueError):
            self.deliver()

    def test_invalid_or_incomplete_evidence_blocks_packaging(self):
        events = deepcopy(self.events)
        for invalid in [events[:-1], events + [events[-1]], list(reversed(events)),
                        events[:-1] + [dict(events[-1], status="failed")],
                        events[:-1] + [dict(events[-1], status="built")]]:
            with self.subTest(last=invalid[-1]), self.assertRaises(ValueError):
                self.events = invalid
                self.deliver()
        self.events = events
        self.pins.pop("form_schema")
        with self.assertRaises(ValueError):
            self.deliver()

    def test_reject_mismatched_models_and_task_graph(self):
        self.models["cart"]["id"] = "bogus"
        with self.assertRaises(ValueError):
            self.deliver()
        self.models["cart"]["id"] = "cart"
        self.plan["board"]["tasks"][1]["depends"] = []
        with self.assertRaises(ValueError):
            self.deliver()

    def test_manifest_format_and_safety(self):
        digest = hashlib.sha256("عربي".encode()).hexdigest()
        self.assertEqual(factory_delivery.manifest({"test.md": "عربي"}), digest + "  test.md\n")
        for name in ["../bad", "a\nb", "--command", "SHA256SUMS"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                factory_delivery.manifest({name: "contents"})

    @unittest.skipUnless(shutil.which("sha256sum"), "GNU sha256sum required")
    def test_sha256sum_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = self.deliver()
            files["SHA256SUMS"] = factory_delivery.manifest(files)
            for name, text in files.items():
                (Path(tmp) / name).write_text(text, encoding="utf-8")
            cmd = ["sha256sum", "--quiet", "-c", "SHA256SUMS"]
            subprocess.run(cmd, cwd=tmp, check=True)
            (Path(tmp) / "README.md").write_text("modified")
            self.assertNotEqual(subprocess.run(cmd, cwd=tmp, capture_output=True).returncode, 0)
