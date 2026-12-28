"""Local alias handoff and policy checks. No host or network invocation."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
from design_gate import fingerprint
from interview import research_scope, research_technology
from policy import Policy


class InterviewHandoff(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / "project"
        self.project.mkdir()
        self.answers = dict(goal="حجز خاص", name="PrivateClient", conversation_language="ar",
                            mode="existing", platforms=["ويب", "PrivateConsole"], budget="low",
                            autonomy="delegate", research="allowed")

    def test_resume_via_other_installed_alias_preserves_arabic_and_read_only_inventory(self):
        subprocess.check_output([sys.executable, ROOT / "setup_agentc.py", "install",
                                 "--project", self.project, "--apply"])
        (self.project / "package.json").write_text('{"dependencies":{"react":"18"}}')

        def invoke(alias, data, *flags):
            entry = self.project / alias / "skills/agentc/scripts/agentc.py"
            return json.loads(subprocess.check_output(
                [sys.executable, "-B", entry, "--project", self.project, "--input", "-", *flags],
                input=json.dumps(data).encode(), env={"HOME": str(self.home)},
            ))

        invoke(".agents", self.answers, "--save")
        before = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        resumed = invoke(".claude", {}, "--request", "استكمل", "--preview-plan")
        self.assertEqual(resumed["answers"]["goal"], "حجز خاص")
        self.assertEqual(resumed["answers"]["conversation_language"], "ar")
        self.assertIn("React", json.dumps(resumed["observed"]))
        self.assertNotIn("goal", resumed["questions"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()})

    def test_quote_scope_omits_private_fields_and_costs_stay_local(self):
        policy = Policy(self.home / "store", self.project)
        policy.configure("owner", "1")
        lookup = Mock()
        args = (5000, policy, "owner", "catalogue", lookup)
        scope = research_scope(self.answers)
        self.assertNotIn("Private", json.dumps(scope))
        with self.assertRaises(PermissionError):
            research_technology(self.answers, *args)
        policy.approve("owner", "technology-research", "catalogue", fingerprint(scope))
        with self.assertRaises(PermissionError):
            research_technology(dict(self.answers, platforms=["mobile"]), *args)
        lookup.assert_not_called()
        lookup.return_value = {
            stack: dict(monthly_cents=cost, evidence=f"quote-{i}")
            for i, (stack, cost) in enumerate(zip(scope["stacks"], [5000, 5100, None]))
        }
        result = research_technology(self.answers, *args)
        lookup.assert_called_once_with(scope["query"], tuple(scope["stacks"]))
        choices = [result["recommendation"], *result["alternatives"]]
        self.assertEqual({r["monthly_cents"]: r["within_budget"] for r in choices},
                         {5000: True, 5100: False, None: None})
        self.assertNotIn("PrivateClient", json.dumps(result))
