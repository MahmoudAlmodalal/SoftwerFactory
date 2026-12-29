import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from design_gate import DecisionStore
from policy import Policy


class DecisionTest(unittest.TestCase):
    def test_scoped(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "project"
            root.mkdir()
            p = Policy(Path(d) / "vault", root)
            p.configure("owner", "v1")
            gate = DecisionStore(p)
            inputs = {
                "scope": "book",
                "views": {"data": "abc", "state": "def"},
                "budget": 90,
                "acceptance": "ok",
            }
            self.assertFalse(gate.check("owner", "F1", inputs)["allowed"])
            for reviewer in ("owner", "OWNER", " owner "):
                with self.assertRaises(PermissionError):
                    gate.review("owner", reviewer, "data", "abc", "no", "no", "x")
            gate.review(
                "owner",
                "reviewer",
                "data",
                "abc",
                "evidence",
                "two alternatives",
                "check",
            )
            gate.review(
                "owner",
                "reviewer",
                "state",
                "def",
                "evidence",
                "two alternatives",
                "check",
            )
            gate.decide("owner", "data", "abc", "approve")
            gate.decide("owner", "state", "def", "approve")
            gate.authorize("owner", "F1", inputs)
            self.assertTrue(gate.check("owner", "F1", inputs)["allowed"])
            self.assertFalse(
                gate.check("owner", "F1", dict(inputs, budget=120))["allowed"]
            )
            changed = dict(inputs, views={"data": "changed", "state": "def"})
            self.assertEqual(gate.check("owner", "F1", changed)["pending"], ["data"])
            gate.decide("owner", "state", "def", "defer")
            self.assertFalse(gate.check("owner", "F1", inputs)["allowed"])

    def test_independent_contract_and_decision_history(self):
        from design_gate import fingerprint
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "client"
            project.mkdir()
            policy = Policy(Path(tmp) / "vault", project)
            policy.configure("owner", "v1")
            gate = DecisionStore(policy)
            contract = {"id": "trust", "observed": [], "project": "client"}
            contract["revision"] = fingerprint(contract)
            report = dict(risk="PII", evidence="contract", improvement="minimize",
                          verification="schema test", disposition="fixed",
                          cost="low", performance="neutral", security="less exposure",
                          maintenance="versioned")
            with self.assertRaises(ValueError):
                gate.review_contract("dev", "reviewer", dict(contract, id="data"), report)
            gate.review_contract("dev", "reviewer", contract, report)
            for action in ("approve", "revise", "defer"):
                gate.decide("owner", "trust", contract["revision"], action)
            self.assertEqual(gate.history("trust", contract["revision"]),
                             ["approve", "revise", "defer"])
