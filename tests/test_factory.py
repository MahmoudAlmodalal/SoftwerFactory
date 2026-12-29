import base64
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import factory
import studio_api
import studio_board


class Factory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "app"
        self.root.mkdir()
        self.w = studio_api.Workspace(self.root, self.home)

    def plan(self, goal):
        return self.w.request("factory.plan", {"goal": goal})

    def test_decompose_and_reject_stale(self):
        plan = self.plan("متجر مع سلة ودفع ولوحة إدارة")
        features = plan["board"]["features"]
        self.assertEqual([f["id"] for f in features], ["catalog", "cart", "checkout", "dashboard"])
        self.assertEqual(features[2]["depends"], ["cart"])
        self.assertEqual(len(plan["board"]["tasks"]), 12)
        self.assertIn("الدفع الحقيقي", plan["pending"])
        with self.assertRaises(ValueError):
            self.w.request("factory.build", dict(plan, goal="نظام حجوزات"))
        self.assertFalse((self.root / ".agentc/factory").exists())

    def test_unsupported_goal_stays_a_draft(self):
        plan = self.plan("Build a Markdown editor and export PDFs")
        self.assertFalse(plan["board"]["tasks"])
        with self.assertRaises(ValueError):
            self.w.request("factory.build", plan)
        response = self.w.request("factory.agents", plan)
        self.assertEqual(len(response["doc"]["features"]), 3)
        preview = self.w.request("preview", response)
        build = preview["phase2"]["backlog"]["tasks"][1]
        self.assertIn("specification", build["views"])
        self.assertNotIn("views", build["blockers"])
        self.assertEqual(preview["diagrams"]["sources"], {})
        self.assertTrue(response["questions"])
        self.assertFalse(self.w.state()["draft"])

    def test_plan_forwards_scope_and_acceptance_to_agent(self):
        task = dict(id="cart", objective="Add a cart", role="Developer", depends=[],
                    skills=["ui"], acceptance="remove item", constraints="offline only",
                    tool="codex", allowed_paths=["cart.ts"], token_ceiling=300, blockers=[])
        card = {"id": "c", "tasks": ["cart"]}
        node = studio_board._preview({"cards": [card]}, card, [task])["workflow"]["nodes"][0]
        self.assertEqual(node["skills"], ["ui"])
        self.assertEqual(node["paths"], ["cart.ts"])
        self.assertIn("remove item", node["prompt"])
        self.assertIn("offline only", node["prompt"])

    def test_agent_install_uses_reviewed_sources(self):
        skill = self.home / ".agents/skills/tdd"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: tdd\ndescription: Test\n---\nTest first")
        plan = self.plan("نظام حجوزات")
        result = factory.agent_plan(self.root, self.home, plan, True)
        match = next(m for m in result["skills"] if m["id"] == "tdd")
        self.assertEqual(match["status"], "needs-review")
        self.assertFalse((self.root / ".agents").exists())
        policy = self.home / ".config/agentc/approvals.json"
        policy.parent.mkdir(parents=True)
        policy.write_text(json.dumps({"tdd":dict(match, source="local-test", commit="a"*40,
                                    license="MIT", risk="medium", approved=True, tested=True)}))
        result = factory.agent_plan(self.root, self.home, plan, True)
        self.assertTrue((self.root / ".agents/skills/tdd/SKILL.md").is_file())
        self.assertEqual(result["doc"]["studio"]["workflow"]["nodes"][1]["skills"], ["tdd"])
        self.assertEqual(self.w.request("preview", result)["phase2"]["backlog"]["tasks"][1]["skills"], ["tdd"])

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_real_stdio_tests_repair_resume_and_zip(self):
        plan = self.plan("متجر مع دفع ولوحة إدارة وحجوزات ومهام ومصاريف وعملاء </script><script>throw 0</script>")
        plan["board"]["tasks"][1]["allowed_paths"] = ["../../evil"]
        result = self.w.request("factory.build", plan)
        self.assertFalse((self.home / "evil").exists())
        folder = Path(result["folder"])
        self.assertNotIn("<script>throw", result["page"])
        self.assertIn("form_schema", result["pins"])
        self.assertEqual(len(result["events"]), 24)
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(result["bundle"]))) as z:
            self.assertEqual(z.read("index.html").decode(), result["page"])
            subprocess.run(["node", "-"], input=z.read("test.cjs"), check=True)
        damaged = folder / "models/catalog.json"
        damaged.write_text("bad")
        result = self.w.request("factory.build", plan)
        statuses = {event["task"]:event["status"] for event in result["events"]}
        self.assertEqual(statuses["catalog-build"], "repaired")
        self.assertEqual(statuses["tasks-build"], "resumed")
        self.assertEqual(json.loads(damaged.read_text())["id"], "catalog")

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_fails_closed_and_no_link_writes(self):
        plan = self.plan("قائمة مهام")
        with patch.object(factory.managers, "call_registered", side_effect=ValueError("unavailable")) as call:
            with self.assertRaises(ValueError):
                self.w.request("factory.build", plan)
            self.assertEqual(call.call_count, 2)
        folder = self.root / ".agentc/factory" / plan["id"]
        self.assertFalse((folder / "app.zip").exists())
        (folder / "models").symlink_to(self.home)
        with self.assertRaises(ValueError):
            self.w.request("factory.build", plan)
        self.assertFalse((self.home / "tasks.json").exists())
