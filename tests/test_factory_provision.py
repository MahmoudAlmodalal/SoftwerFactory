import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import factory
import factory_provision as provision
import managers

SERVER = '''#!/usr/bin/python3 -I
import json, os, sys
assert "TEST_SECRET" not in os.environ
for line in sys.stdin:
    req = json.loads(line)
    assert req["method"] in ("initialize", "notifications/initialized", "tools/list")
    if "id" in req:
        result = ({"protocolVersion":"2025-06-18"} if req["method"] == "initialize"
                  else {"tools":[{"name":"demo"}]})
        print(json.dumps({"id":req["id"],"result":result}), flush=True)
'''


class Provision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "app"
        self.root.mkdir()
        self.registry = self.home / provision.REGISTRY
        self.registry.parent.mkdir(parents=True)
        self.path = managers._project_settings(self.home, self.root)
        self.info = {"mode": "balanced", "assignments": {"booking": {"mcp": ["playwright"]}}}
        self.rows = []

    def candidate(self, text=SERVER):
        script = self.home / f"server-{len(self.rows)}"
        script.write_text(text)
        script.chmod(0o700)
        self.rows.append({"command": str(script), "sha256": hashlib.sha256(script.read_bytes()).hexdigest()})
        return script

    def prepare(self, apply=False, root=None):
        self.registry.write_text(json.dumps({"servers":{"playwright":self.rows,"github": self.rows}}))
        return provision.provision(root or self.root, self.home, self.info, apply=apply)["mcp"]

    def approve(self):
        for row, attempt in zip(self.rows, self.prepare()[0]["attempts"]):
            row["approval"] = attempt["digest"]

    def test_preview_approval_and_selected_only(self):
        script = self.candidate()
        with patch("managers._probe", side_effect=AssertionError("unexpected launch")):
            self.assertEqual(self.prepare(True)[0]["status"], "approval-required")
            self.approve()
            self.assertEqual(self.prepare()[0]["status"], "approved")
            self.assertFalse(self.path.exists())
        with patch.dict(os.environ, TEST_SECRET="private"):
            result = self.prepare(True)
        self.assertNotIn("private", str(result))
        self.assertEqual(result[0]["status"], "installed")
        self.assertEqual(json.loads(self.path.read_text())["mcpServers"],
                         {"playwright":{"command":str(script),"env_vars":[]}})
        self.assertEqual(self.prepare(True)[0]["status"], "configured")

    def test_fallback_skips_unhealthy_candidates(self):
        self.candidate(SERVER.replace('[{"name":"demo"}]', '[]'))
        self.candidate("#!/usr/bin/python3\nraise SystemExit(1)\n")
        best = self.candidate()
        self.approve()
        result = self.prepare(True)[0]
        self.assertEqual([item["status"] for item in result["attempts"]],
                         ["unhealthy", "unhealthy", "installed"])
        self.assertEqual(json.loads(self.path.read_text())["mcpServers"]["playwright"]["command"], str(best))

    def test_wrong_project_pin_and_credentials(self):
        script = self.candidate()
        self.approve()
        other = self.home / "other"
        other.mkdir()
        with patch("managers._probe", side_effect=AssertionError("unexpected launch")):
            self.assertEqual(self.prepare(True, other)[0]["status"], "approval-required")
            script.write_text(SERVER + "# changed\n")
            self.assertEqual(self.prepare(True)[0]["status"], "pin-mismatch")
            self.rows[0]["env_vars"] = ["SECRET"]
            self.assertEqual(self.prepare(True)[0]["status"], "invalid-candidate")
        self.assertFalse(self.path.exists())

    def test_does_not_replace_live_configuration(self):
        self.candidate()
        self.approve()
        settings = self.home / ".claude.json"
        for row in ({"disabled": True}, {"url": "https://host.invalid"}):
            previous = json.dumps({"mcpServers": {"playwright-mcp":row}})
            settings.write_text(previous)
            self.assertEqual(self.prepare(True)[0]["status"], "disabled" if "disabled" in row else "configured")
            self.assertEqual(settings.read_text(), previous)
            self.assertFalse(self.path.exists())

    def test_operator_registry_and_local_mode(self):
        self.candidate()
        self.approve()
        self.registry.chmod(0o666)
        with self.assertRaises(ValueError):
            self.prepare(True)
        self.info["mode"] = "local"
        self.assertFalse(self.prepare(True))
        self.assertFalse(self.path.exists())

    def test_project_executable_rejected(self):
        script = self.candidate()
        self.rows[0]["command"] = str(script.rename(self.root / "server"))
        self.assertEqual(self.prepare(True)[0]["status"], "invalid-candidate")

    def test_skill_rechecked_at_installation(self):
        skill = self.home / ".agents/skills/tdd"
        skill.mkdir(parents=True)
        source = skill / "SKILL.md"
        source.write_text("---\nname: tdd\ndescription: Test\n---\nTest first")
        plan = factory.plan_goal("نظام حجوزات", factory.sources())
        preview = factory.agent_plan(self.root, self.home, plan)
        match = next(m for m in preview["skills"] if m["id"] == "tdd")
        policy = self.registry.with_name("approvals.json")
        policy.write_text(json.dumps({"tdd":dict(match, source="local-test", commit="a"*40,
                                    license="MIT", risk="medium", approved=True, tested=True)}))
        info = factory.agent_plan(self.root, self.home, plan)["capabilities"]
        self.assertEqual(provision.provision(self.root, self.home, info)["skills"][0]["status"], "installable")
        self.assertFalse((self.root / ".agents").exists())
        original = source.read_text()
        source.write_text(original + "modified")
        self.assertNotEqual(provision.provision(self.root, self.home, info, apply=True)["skills"][0]["status"],
                            "installed")
        self.assertFalse((self.root / ".agents").exists())
        source.write_text(original)
        self.assertEqual(provision.provision(self.root, self.home, info, apply=True)["skills"][0]["status"],
                         "installed")
        self.assertTrue((self.root / ".agents/skills/tdd/SKILL.md").is_file())
