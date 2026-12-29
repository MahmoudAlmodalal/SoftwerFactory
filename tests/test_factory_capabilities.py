import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import agentc
from factory_capabilities import select
import managers


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "app"
        self.root.mkdir()
        installed = patch("managers.shutil.which", side_effect=lambda name: "/bin/" + name)
        installed.start()
        self.addCleanup(installed.stop)
        self.features = [
            {"id": "booking", "title": "حجز مواعيد"},
            {"id": "db", "title": "Supabase schema"},
            {"id": "integration", "title": "ربط الميزات"},
            {"id": "git", "title": "GitHub pull request"},
        ]
        self.answers = dict(
            goal="تطبيق ويب لحجز مواعيد عيادة", platforms="ويب", features=self.features,
            stack="React, Supabase",
            routing={"allowed": ["claude", "codex", "gemini"], "tokens": 24000,
                     "scores": {"codex": 90, "claude": 80}, "costs": {"codex": 5, "claude": 2}},
        )
        self.plan = agentc.discover(self.root, self.answers, False)
        agentc.prepare(self.plan, self.root, self.home)
        self.work = self.plan["phase2"]
        self.resolution = self.work["skills"]

    def activate(self, *names):
        for row in self.resolution["matches"]:
            if row["id"] in names:
                row.update(status="eligible", sha256="a"*64, installation="active")
                self.resolution["activated"].append(row["id"])

    def test_scope_is_per_feature_and_never_assigns_discovery(self):
        self.activate("tdd", "grilling", "security-audit-skill", "react-best-practices",
                      "supabase-postgres-best-practices")
        before = copy.deepcopy(self.plan)
        result = select(self.features, self.plan)
        self.assertEqual(self.plan, before)
        choices = result["assignments"]
        self.assertEqual(set(choices["booking"]["skills"]),
                         {"tdd", "security-audit-skill", "react-best-practices"})
        self.assertEqual(set(choices["db"]["skills"]), {"tdd", "supabase-postgres-best-practices"})
        self.assertEqual(choices["db"]["mcp"], ["supabase"])
        self.assertEqual(choices["booking"]["mcp"], ["playwright"])
        self.assertEqual(choices["git"]["mcp"], ["github"])
        self.assertTrue(choices["booking"]["reasons"])
        self.assertEqual(result["team"]["execution"], "proposal-only")

    def test_drift_and_missing_pins_never_activate(self):
        self.activate("tdd", "react-best-practices", "security-audit-skill")
        rows = {r["id"]: r for r in self.resolution["matches"]}
        rows["tdd"]["installation"] = "drift"
        rows["security-audit-skill"].pop("sha256")
        rows["react-best-practices"].pop("installation")
        rows["grilling"].update(status="eligible", sha256="b"*64)
        result = select(self.features, self.plan)
        self.assertFalse(result["assignments"]["booking"]["skills"])
        self.assertEqual(result["installable"], ["react-best-practices"])
        self.assertIn({"kind": "skill", "id": "tdd", "status": "drift"}, result["diagnostics"])
        self.assertIn({"kind": "skill", "id": "security-audit-skill", "status": "missing-pin"},
                      result["diagnostics"])

    def test_approved_alternative_selected_only_after_activation(self):
        self.plan["proposals"].append({"id":"ui-alternative", "role":"Designer", "kind":"skill"})
        self.resolution["matches"].append({"id":"ui-alternative", "status":"eligible", "sha256":"c"*64})
        self.assertIn("ui-alternative", select(self.features, self.plan)["installable"])
        self.activate("ui-alternative")
        self.assertIn("ui-alternative", select(self.features, self.plan)["assignments"]["booking"]["skills"])

    def test_model_and_cost_modes_preserve_ceiling_and_supported_hosts(self):
        self.work["team"]["models"] = {"codex": "approved-code-model", "claude":"sonnet"}
        for mode, first, tokens in (("quality", "codex", 24000), ("economy", "claude", 12000)):
            result = select(self.features, self.plan, mode)
            routing = result["team"]["routing"]
            self.assertEqual(routing["assign"]["Developer"], first)
            self.assertNotEqual(routing["assign"]["Reviewer"], first)
            self.assertNotIn("gemini", routing["allowed"])
            self.assertEqual(routing["tokens"], tokens)
            self.assertEqual(result["budget"]["allocated"] + result["budget"]["reserve"], 24000)
            again = managers.team(self.plan, routing, self.home)
            self.assertEqual(again["models"], self.work["team"]["models"])
        self.answers["routing"]["assign"] = {"Developer": "claude"}
        self.assertEqual(select(self.features, self.plan, "quality")["team"]["assign"]["Developer"], "claude")

    def test_blocked_host_and_server_are_not_proposed(self):
        self.work["team"]["models"]["codex"] = "--invalid"
        for server in self.work["mcp"]["servers"]:
            server.update(status="disabled", argv=["secret"])
        result = select(self.features, self.plan)
        self.assertEqual(result["team"]["ranked"], ["claude"])
        self.assertNotIn("secret", str(result))
        self.assertTrue(all(not a["mcp"] for a in result["assignments"].values()))
        self.work["team"]["ranked"] = ["codex"]
        self.assertTrue(select(self.features, self.plan)["team"]["blocked"])

    def test_local_never_enables_hosts_or_remote_mcp(self):
        result = select(self.features, self.plan, "local")
        self.assertTrue(result["team"]["blocked"])
        self.assertTrue(all(not a["mcp"] for a in result["assignments"].values()))
        self.assertTrue(managers.team(self.plan, result["team"]["routing"])["blocked"])

    def test_invalid_mode_ids_and_budget(self):
        with self.assertRaises(ValueError):
            select(self.features, self.plan, "unsupported")
        with self.assertRaises(ValueError):
            select(self.features * 2, self.plan)
        self.work["team"]["token_limit"] = 1
        with self.assertRaises(ValueError):
            select(self.features, self.plan)
