import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import delivery
import monitoring
import policy
import recovery


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        app = self.root / "app"
        app.mkdir()
        self.policy = policy.Policy(self.root / "store", app)
        self.policy.configure("owner", "v1")
        self.target = delivery.Target(self.policy)
        self.recovery = recovery.rehearse(
            self.policy, "owner", "CREATE TABLE extra(id);"
        )
        self.quality = {
            "mode": "fixture",
            "merge_allowed": True,
            "hidden": "CUSTOMER",
            "gates": dict.fromkeys(
                ("code", "tests", "security", "acceptance", "product"), "passed"
            ),
            "revision": {
                "head": "1" * 40,
                "base": "2" * 40,
                "candidate": "3" * 40,
                "acceptance": "fixture",
                "policy": "v1",
            },
        }
        self.checks = dict.fromkeys(
            ("integration", "regression", "performance", "security", "operations"),
            "passed",
        )
        self.package = delivery.prepare(1, self.quality, self.checks, self.recovery)
        self.release = delivery.digest(self.package)
        self.merges = 0

    def merge(self, revision):
        self.merges += 1
        return {
            "merged": "4" * 40,
            "parents": [revision["base"], revision["head"]],
            "version": self.merges,
        }

    def test_handover(self):
        self.assertNotIn(b"CUSTOMER", self.package)
        first = self.root / "clean"
        delivery.install(self.package, self.release, first)
        restored = self.root / "restored"
        delivery.install(self.package, self.release, restored)
        self.assertEqual(
            (first / "index.html").read_bytes(), (restored / "index.html").read_bytes()
        )
        self.assertIn("Release 1", (first / "index.html").read_text())
        dirty = json.loads(self.package)
        dirty[".env"] = "CUSTOMER"
        extra = json.dumps(dirty, sort_keys=True).encode()
        with self.assertRaises(ValueError):
            delivery.install(extra, delivery.digest(extra), self.root / "bad")

    def test_release_request_and_tracker_merge(self):
        tracker = Mock()
        tracker.pull.return_value = {"branch": "staging", "base": "main", "pr": 7}
        tracker.candidate.return_value = {
            key: self.quality["revision"][key] for key in ("head", "base", "candidate")
        }
        tracker.merge.return_value = {"merged": "4" * 40}
        request = delivery.request_release(tracker, "T57", self.package, lambda sha: 1)
        self.assertIn(self.release, tracker.pull.call_args.kwargs["evidence"])
        tracker.merge.assert_not_called()
        self.policy.approve("owner", "deploy", "test", self.release)
        self.target.deploy("owner", self.package, request)
        tracker.merge.assert_called_once_with("T57", tracker.candidate.return_value)

    def test_gates(self):
        for bad in [
            dict(self.recovery, restored=False),
            dict(self.recovery, status="failed"),
        ]:
            with self.assertRaises(ValueError):
                delivery.prepare(1, self.quality, self.checks, bad)
        with self.assertRaises(ValueError):
            delivery.prepare(
                1, dict(self.quality, merge_allowed=False), self.checks, self.recovery
            )
        del self.checks["performance"]
        with self.assertRaises(ValueError):
            delivery.prepare(1, self.quality, self.checks, self.recovery)

    def test_exact_scope_provenance_and_unknown(self):
        self.policy.approve("owner", "deploy", "staging", self.release)
        with self.assertRaises(PermissionError):
            self.target.deploy("owner", self.package, self.merge)
        self.policy.approve("owner", "deploy", "test", self.release)
        other = delivery.prepare(2, self.quality, self.checks, self.recovery)
        with self.assertRaises(PermissionError):
            self.target.deploy("owner", other, self.merge)
        self.assertEqual(self.merges, 0)
        with self.assertRaises(ValueError):
            self.target.deploy(
                "owner", self.package, lambda rev: dict(self.merge(rev), version=9)
            )
        self.assertIsNone(self.target.live())
        with self.assertRaises(RuntimeError):
            delivery.Target(self.policy).deploy("owner", self.package, self.merge)
        self.assertEqual(self.merges, 1)

    def test_restart_and_scoped_rollback(self):
        self.policy.approve("owner", "deploy", "test", self.release)
        with self.assertRaises(ConnectionError):
            self.target.deploy("owner", self.package, self.merge, interrupt=True)
        target = delivery.Target(self.policy)
        receipt = target.deploy("owner", self.package, self.merge)
        self.assertEqual(receipt["release"], self.release)
        self.assertEqual(receipt["health"], "passed")
        self.assertEqual(self.merges, 1)
        self.quality["revision"].update(
            head="5" * 40, candidate="6" * 40, base="4" * 40
        )
        other = delivery.prepare(2, self.quality, self.checks, self.recovery)
        second = delivery.digest(other)
        monitor = monitoring.Monitor(
            self.policy, "owner", target.live, ["availability"], 60
        )
        self.policy.approve("owner", *monitor.scope)
        ticket = monitor.observe(
            "availability", self.release, "failed", {"context": "CUSTOMER"}
        )
        with self.assertRaises(PermissionError):
            target.deploy("owner", other, self.merge)
        self.policy.approve("owner", "deploy", "test", second)
        target.deploy("owner", other, self.merge)
        self.assertEqual(target.live(), second)
        monitor.repair(ticket, "regression", 12, second)
        monitor.observe("availability", second, "healthy", {})
        self.assertEqual(monitor.tickets()[0]["state"], "closed")
        with self.assertRaises(PermissionError):
            target.rollback("owner", self.release)
        self.policy.approve("owner", "rollback", "test", second + "->" + self.release)
        target.rollback("owner", self.release)
        self.assertEqual(target.live(), self.release)
        self.assertEqual(self.merges, 2)
