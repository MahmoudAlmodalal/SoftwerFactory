import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import factory
import factory_model
import studio_api


class AgentPlan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.workspace = studio_api.Workspace(self.root, self.home)
        self.goal = "منصة تعليمية فيها طلاب ومدرسين وامتحانات ودفع إلكتروني"
        self.plan = self.workspace.request("factory.plan", {"goal": self.goal})

    def test_routing_and_dependencies_are_executable_graph_inputs(self):
        plan = self.workspace.request("factory.agents", dict(self.plan, mode="economy"))
        rows = {f["id"]: f for f in plan["doc"]["features"]}
        self.assertTrue({"students", "teachers"} <= set(rows["exams"]["depends"]))
        self.assertNotIn("cart", rows)
        self.assertEqual(plan["capabilities"]["budget"]["allocated"], len(rows) * 3000)
        self.assertEqual(len(plan["brief"]["prd"]["requirements"]), len(rows))
        simulation = self.workspace.request("simulate", plan)
        self.assertEqual(simulation["graph"]["parallel"], 3)
        self.assertEqual(simulation["estimate"], simulation["budget"])
        self.assertFalse(simulation["conflicts"])
        self.assertFalse(self.workspace.state()["draft"])

    def test_local_mode_and_saved_token_cap(self):
        info = factory.agent_plan(self.root, self.home, self.plan, mode="local",
                                  routing={"tokens": 510})
        self.assertEqual(info["doc"]["routing"]["allowed"], [])
        self.assertEqual(info["doc"]["studio"]["workflow"]["budget"], 510)
        self.assertTrue(all(not row["mcp"] for row in info["capabilities"]["assignments"].values()))

    @patch("factory_model.HTTPConnection")
    def test_ollama_proposes_features_only(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        feature = {"id": "forum", "title": "Discussion", "acceptance": "Show submitted replies"}
        def reply(data):
            response.read.return_value = json.dumps({"done": True, "response": json.dumps(data)}).encode()
            return factory_model.generate("demo:1", self.goal)
        proposed = reply([feature])
        connection.assert_called_once_with("127.0.0.1", 11434, timeout=90)
        doc = factory.agent_plan(self.root, self.home, self.plan, payload=proposed)["doc"]
        self.assertEqual(doc["features"][0]["id"], "forum")
        with self.assertRaises(ValueError):
            reply([dict(feature, host="other")])
        response.status = 302
        with self.assertRaises(ValueError):
            reply([feature])
        self.assertEqual(connection.return_value.close.call_count, 3)

    def test_intent_and_unmatched_work(self):
        self.assertFalse(self.plan["board"]["features"])
        clinic = self.workspace.request("factory.plan", {"goal": "عيادة بدون دفع"})
        self.assertEqual([f["id"] for f in clinic["board"]["features"]], ["booking"])
        self.assertNotIn("payments", {f["id"] for f in self.workspace.request(
            "factory.agents", clinic)["doc"]["features"]})
        tasks = self.workspace.request("factory.plan", {"goal": "task tracker with comments and metrics"})
        self.assertEqual(tasks["pending"], ["comments", "metrics"])

    def test_stale_workflow_requires_refresh_and_literal_prompt(self):
        p = self.workspace.request("factory.plan", {"goal": "Tasks {{name}}"})
        result = self.workspace.request("factory.agents", p)
        first = self.workspace.request("simulate", result)
        self.assertIn("Factory · requirements", first["blockers"])
        self.assertIn("{{name}}", first["graph"]["nodes"][1]["prompt"])
        doc = result["doc"]
        doc["features"][0]["acceptance"] = "verify the current revision"
        stale = self.workspace.request("simulate", result)
        self.assertTrue(any("تغيّرت" in b for b in stale["blockers"]))
        doc["studio"]["workflow"] = self.workspace.request("preview", result)["factoryWorkflow"]
        refreshed = self.workspace.request("simulate", result)
        self.assertFalse(any("تغيّرت" in b for b in refreshed["blockers"]))
        self.assertNotEqual(first["simulation"], refreshed["simulation"])

    @patch("factory_model.HTTPConnection")
    def test_no_cloud_model(self, connect):
        with self.assertRaises(ValueError):
            factory_model.generate("example:cloud", self.goal)
        connect.assert_not_called()

    def test_custom_form_builds_and_round_trips(self):
        forms = {"forms": [{"title": "المشتريات", "fields": [["السعر", "number"],
                           ["الصنف", "text"], ["العدد", "number"]], "sum": 0, "unique": [1]}]}
        data = {"goal": "سجل المشتريات", "forms": forms}
        plan = self.workspace.request("factory.plan", data)
        self.assertEqual(len(plan["board"]["features"]), 1)
        data["id"] = plan["id"]
        result = self.workspace.request("factory.build", data)
        output = Path(result["folder"])
        self.assertEqual(forms, json.loads((output / "forms.json").read_text()))
        self.assertIn("forms.json", (output / "SHA256SUMS").read_text())
        self.assertEqual(self.workspace.request("factory.status", data)["status"], "complete")
        forms["forms"][0]["title"] = "الطلبات"
        with self.assertRaises(ValueError):
            self.workspace.request("factory.build", data)
