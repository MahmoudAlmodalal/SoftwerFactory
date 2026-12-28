import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import monitoring
import policy


class MonitoringTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = 0
        self.live = "a" * 64
        self.monitor = self.create("one")

    def create(self, name):
        project = self.root / name
        project.mkdir()
        gate = policy.Policy(self.root / "store", project)
        gate.configure("owner", "v1")
        return monitoring.Monitor(
            gate,
            "owner",
            lambda: self.live,
            ("availability",),
            60,
            clock=lambda: self.now,
        )

    def report(self, monitor, status="failed", **kwargs):
        return monitor.observe(
            "availability", self.live, status, {"private": "CUSTOMER"}, **kwargs
        )

    def test_scope_retention_and_isolation(self):
        monitor = self.monitor
        with self.assertRaises(PermissionError):
            self.report(monitor)
        other = self.create("two")
        for tracker in (monitor, other):
            tracker.policy.approve("owner", *tracker.scope)
            self.report(tracker)
        self.report(monitor)
        self.assertEqual(len(monitor.tickets()), 1)
        self.assertEqual(monitor.tickets()[0]["count"], 2)
        self.assertEqual(other.tickets()[0]["count"], 1)
        self.assertNotIn("CUSTOMER", str(monitor.tickets()))
        self.assertFalse(
            monitor.policy.request("owner", "deploy", "test", self.live)["allowed"]
        )
        with self.assertRaises(ValueError):
            monitor.observe("latency", self.live, "failed", {})
        with self.assertRaises(ValueError):
            monitor.observe("availability", "b" * 64, "failed", {})
        monitor.policy.revoke("owner", *monitor.scope)
        with self.assertRaises(PermissionError):
            self.report(monitor)
        self.now = 60
        self.assertEqual(other.tickets(), [])

    def test_fix_needs_new_live_release_and_follow_up(self):
        monitor = self.monitor
        monitor.policy.approve("owner", *monitor.scope)
        ticket = self.report(monitor)
        self.report(monitor, "healthy")
        self.assertEqual(monitor.tickets()[0]["state"], "open")
        with self.assertRaises(ValueError):
            monitor.repair(ticket, "regression", 23, self.live)
        self.live = "c" * 64
        monitor.repair(ticket, "regression", 23, self.live)
        self.assertEqual(monitor.tickets()[0]["state"], "verifying")
        self.report(monitor, "healthy")
        self.assertEqual(monitor.tickets()[0]["state"], "closed")

    def test_project_report_and_reversible_experiment(self):
        counts = monitoring.report(
            [
                {
                    "tokens": 30,
                    "cost_cents": 2,
                    "human_minutes": 4,
                    "defect": "regression",
                    "check": "tests",
                    "customer": "CUSTOMER",
                }
            ]
            * 2
        )
        self.assertNotIn("CUSTOMER", str(counts))
        self.assertEqual(counts["tokens"], 60)
        self.assertEqual(counts["repeats"], {"regression": 1})
        self.assertEqual(counts["detected_by"], {"tests": 2})
        options = monitoring.Experiments()
        options.trial("batch", 2, lambda size: [True, size < 2])
        self.assertEqual(options.batch, 1)
        self.assertEqual(options.history[-1]["outcome"], "rolled_back")
        options.trial("batch", 2, lambda size: [True, size == 2])
        self.assertEqual(options.batch, 2)
        with self.assertRaises(PermissionError):
            options.trial("policy", 3, lambda size: [True])
        options.revert()
        self.assertEqual(options.batch, 1)

    def test_restart_sync_repair_and_revocation(self):
        from unittest.mock import Mock
        m = self.monitor
        m.policy.approve("owner", *m.scope)
        number = self.report(m)
        from tracker import Tracker
        unapproved = Mock()
        with self.assertRaises(PermissionError):
            m.sync(number, unapproved)
        unapproved.sync.assert_not_called()
        tracker = Mock(spec=Tracker)
        tracker.api = Mock(repo="org/repo", project="P1")
        m.policy.approve("owner", *m.tracker_scope(tracker))
        tracker._load.return_value = {"issue": 24}
        tracker.sync.return_value = {"issue": 24, "state": "open", "merged": True, "pr": 25}
        self.assertEqual(m.sync(number, tracker), 24)
        restarted = monitoring.Monitor(
            m.policy, "owner", m.live, m.signals, m.retention, m.clock
        )
        self.assertEqual(self.report(restarted), number)
        ticket = restarted.tickets()[0]
        self.assertEqual(ticket["count"], 2)
        self.assertNotIn(b"CUSTOMER", m.path.read_bytes())
        self.live = "c" * 64
        with self.assertRaises(PermissionError):
            restarted.repair(number, "regression", 25, self.live)
        verify = Mock(return_value=True)
        restarted.repair(number, "regression", 25, self.live, verify=verify)
        verify.assert_called_once_with(ticket["task"], 24, 25, self.live)
        m.sync(number, tracker)
        tracker.finish.assert_not_called()
        self.report(m, "healthy")
        m.sync(number, tracker)
        tracker.finish.assert_called_once_with(ticket["task"])
        m.policy.revoke("owner", *m.scope)
        with self.assertRaises(PermissionError):
            restarted.tickets()
        self.now = 61
        m.purge()
        m.policy.approve("owner", *m.scope)
        self.assertEqual(m.tickets(), [])
