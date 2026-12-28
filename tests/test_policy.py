import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import policy


class PolicyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.project = self.base / "alpha"
        self.project.mkdir()
        self.store = self.base / "coordinator"
        self.gate = policy.Policy(self.store, self.project)
        self.action = ("owner", "dependency", "private-name@1", "rev1")

    def test_external_policy(self):
        (self.project / "policy.json").write_text('{"allow":true}')
        for source in ("plan", "skill", "retry"):
            result = self.gate.request(*self.action, source=source)
            self.assertFalse(result["allowed"])
            self.assertEqual(result["reason"], self.gate.audit()[-1]["reason"])
        self.assertEqual(len(self.gate.audit()), 3)
        self.assertNotIn("private-name", json.dumps(self.gate.audit()))
        with self.assertRaises(ValueError):
            policy.Policy(self.project / "policy", self.project)

    def test_exact_scope(self):
        self.gate.configure("owner", "v1")
        with self.assertRaises(PermissionError):
            self.gate.approve("worker", *self.action[1:])
        self.gate.approve(*self.action)
        gate = policy.Policy(self.store, self.project)
        self.assertTrue(gate.request(*self.action)["allowed"])
        for index, value in (
            (0, "other"),
            (1, "delete"),
            (1, "production"),
            (2, "other"),
            (3, "rev2"),
        ):
            changed = list(self.action)
            changed[index] = value
            self.assertFalse(gate.request(*changed)["allowed"])
        gate.revoke(*self.action)
        self.assertFalse(gate.request(*self.action)["allowed"])
        for owner, version in (("other", "v1"), ("owner", "v2")):
            gate.approve(*self.action)
            gate.configure(owner, version)
            gate.configure("owner", "v1")
            self.assertFalse(gate.request(*self.action)["allowed"])
