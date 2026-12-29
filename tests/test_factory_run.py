from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import factory
import factory_run
import studio_api


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = studio_api.Workspace(self.root, self.root.parent)
        self.plan = self.w.request("factory.plan", {"goal": "حجوزات ومهام ولوحة إدارة"})

    def status(self):
        return self.w.request("factory.status", self.plan)

    def test_poll_while_building_and_reject_duplicate(self):
        self.assertEqual(self.status()["status"], "new")
        entered, release = threading.Event(), threading.Event()
        original = factory.compile_model

        def slow(*args):
            entered.set()
            self.assertTrue(release.wait(5))
            return original(*args)

        with patch.object(factory, "compile_model", slow), ThreadPoolExecutor(1) as pool:
            job = pool.submit(self.w.request, "factory.build", self.plan)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.status()["status"], "running")
                with self.assertRaises(ValueError):
                    self.w.request("factory.build", self.plan)
            finally:
                release.set()
            result = job.result()
        self.assertEqual(self.status()["sha256"], result["sha256"])
        self.assertEqual(self.status()["status"], "complete")
        self.assertEqual(self.status()["events"], result["events"])

    def test_independent_tasks_overlap_and_dependents_wait(self):
        both = threading.Barrier(2)
        with factory_run.session(self.root, self.plan) as run:
            def worker(task):
                if task["id"] in ("booking-build", "tasks-build"):
                    both.wait(3)
                if task["id"] == "dashboard-spec":
                    done = {e["task"] for e in run.events}
                    self.assertTrue({"booking-review", "tasks-review"} <= done)
                return "passed"
            run.execute(self.plan["board"]["tasks"], worker, 2)

    def test_failure_and_interruption_can_resume(self):
        with patch.object(factory, "verify", side_effect=ValueError("failed check")):
            with self.assertRaises(ValueError):
                self.w.request("factory.build", self.plan)
        self.assertEqual(self.status()["status"], "failed")
        self.assertIn("rebuild", [e["status"] for e in self.status()["events"]])
        factory_run.Run(factory_run.location(self.root, self.plan), self.plan)
        self.assertEqual(self.status()["status"], "failed")
        self.w.request("factory.build", self.plan)
        self.assertEqual(self.status()["status"], "complete")
        self.assertIn("resumed", [e["status"] for e in self.status()["events"]])
        rows = self.w.request("factory.history", self.plan)
        self.assertEqual([row["status"] for row in rows], ["complete", "failed"])
        self.assertEqual(rows[0]["sha256"], self.status()["sha256"])
        self.assertGreater(rows[0]["resumed"], 0)
