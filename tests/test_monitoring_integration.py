from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from monitoring import Monitor
from policy import Policy
from test_tracker import Remote
from tracker import Tracker


class IncidentFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        project = root / "project"
        project.mkdir()
        self.gate = Policy(root / "vault", project)
        self.gate.configure("owner", "v1")
        self.release = "a" * 64
        self.now = 0
        self.monitor = self.restart()
        self.gate.approve("owner", *self.monitor.scope)
        self.remote = Remote()
        self.flow = Tracker(root / "tracker", self.remote, checks={"qa": 17})

    def restart(self):
        return Monitor(self.gate, "owner", lambda: self.release, ["availability"],
                       60, clock=lambda: self.now)

    def observe(self, event="PRIVATE-MARKER"):
        return self.monitor.observe("availability", self.release, "failed",
                                    {"customer": "PRIVATE-NAME"}, event_id=event)

    def test_replays_count_once_across_workers_and_restart_then_expire(self):
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(set(pool.map(self.observe, ["PRIVATE-MARKER"]*8)), {1})
        self.monitor = self.restart()
        self.assertEqual(self.observe("another"), 1)
        self.assertEqual(self.monitor.tickets()[0]["count"], 2)
        with self.assertRaises(ValueError):
            self.monitor.observe("availability", self.release, "healthy", {},
                                 event_id="another")
        self.assertNotIn(b"PRIVATE", self.monitor.path.read_bytes())
        self.gate.revoke("owner", *self.monitor.scope)
        self.now = 60
        self.monitor.purge()
        self.gate.approve("owner", *self.monitor.scope)
        self.assertEqual(self.monitor.tickets(), [])
        self.assertEqual(self.observe(), 2)

    def test_scope_rechecked_during_probe_and_repair(self):
        check = Mock(return_value=False)
        with self.assertRaises(PermissionError):
            self.monitor.probe("latency", check)
        check.assert_not_called()
        with self.assertRaises(ValueError):
            self.monitor.probe("availability", lambda _: 1)

        def revoke(_):
            self.gate.revoke("owner", *self.monitor.scope)
            return False

        with self.assertRaises(PermissionError):
            self.monitor.probe("availability", revoke)
        with self.assertRaises(PermissionError):
            self.monitor.probe("availability", check)
        check.assert_not_called()
        self.gate.approve("owner", *self.monitor.scope)
        self.assertEqual(self.monitor.tickets(), [])
        number = self.observe()
        self.gate.approve("owner", *self.monitor.tracker_scope(self.flow))
        self.monitor.sync(number, self.flow)
        self.release = "b" * 64

        def replaced(*args):
            self.release = "c" * 64
            return True

        with self.assertRaises(ValueError):
            self.monitor.repair(number, "regression", 10, self.release, verify=replaced)
        self.assertEqual(self.monitor.tickets()[0]["state"], "open")

    def test_interrupted_tracker_sync_cannot_switch_destination(self):
        number = self.observe()
        with self.assertRaises(PermissionError):
            self.monitor.sync(number, self.flow)
        self.assertFalse(self.remote.issues)
        self.gate.approve("owner", *self.monitor.tracker_scope(self.flow))
        self.remote.interrupt.add("issue")
        with self.assertRaises(TimeoutError):
            self.monitor.sync(number, self.flow)
        other = Remote()
        other.project = "OTHER"
        alternate = Tracker(self.flow.root.parent / "other", other)
        self.gate.approve("owner", *self.monitor.tracker_scope(alternate))
        with self.assertRaises(PermissionError):
            self.restart().sync(number, alternate)
        self.assertEqual(other.issues, [])
        self.assertEqual(self.restart().sync(number, self.flow), 7)
        self.observe("next")
        self.monitor.sync(number, self.flow)
        self.assertEqual(len(self.remote.issues), 1)
        self.assertEqual(len(self.remote.items), 1)
        self.assertNotIn("PRIVATE", str(self.remote.issues))
        self.assertNotIn(self.release, str(self.remote.issues))
        self.gate.revoke("owner", *self.monitor.tracker_scope(self.flow))
        with self.assertRaises(PermissionError):
            self.monitor.sync(number, self.flow)

    def test_only_matching_repair_and_fresh_observation_close_work_item(self):
        number = self.observe()
        self.gate.approve("owner", *self.monitor.tracker_scope(self.flow))
        self.monitor.sync(number, self.flow)
        task = self.monitor.tickets()[0]["task"]
        branch = self.flow.start(task, "fix")["branch"]
        self.remote.refs[branch] = "h"
        change = self.flow.pull(task, "fix", scope="Availability", evidence="Test",
                                risks="Regression", missing="Deployment")
        self.flow.protect()
        merged = self.flow.merge(task, self.flow.candidate(task))
        self.release = "b" * 64
        self.assertIsNone(self.monitor.probe("availability", lambda _: True, event_id="before"))
        with self.assertRaises(PermissionError):
            self.monitor.repair(number, "configuration", change["pr"], self.release,
                                verify=lambda *_: 1)
        receipt = (task, merged["issue"], merged["pr"], self.release)
        self.monitor.repair(number, "configuration", change["pr"], self.release,
                            verify=lambda *args: args == receipt)
        self.monitor = self.restart()
        self.monitor.probe("availability", lambda _: True, event_id="before")
        self.monitor.sync(number, self.flow)
        self.assertEqual(self.remote.issues[0]["state"], "open")
        self.assertEqual(self.monitor.probe("availability", lambda _: True,
                                            event_id="after"), number)
        self.release = "a" * 64
        with self.assertRaises(PermissionError):
            self.monitor.sync(number, self.flow)
        self.assertEqual(self.remote.issues[0]["state"], "open")
        self.release = "b" * 64
        self.monitor.sync(number, self.flow)
        self.assertEqual(self.remote.issues[0]["state"], "closed")
        self.assertFalse(self.gate.request("owner", "deploy", "test", self.release)["allowed"])
