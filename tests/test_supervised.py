import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import pilot


class Supervised(unittest.TestCase):
    def receipt(self, verdict, measurement):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        except ImportError:
            self.skipTest("Install the optional cryptography package to sign receipts")
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        keys = patch("pilot.review_keys", return_value={"external": public})
        keys.start()
        self.addCleanup(keys.stop)
        row = self.call("report")["records"][-1]
        data = dict(schema="agentc.pilot.v1", reviewer="external", task=row["task"],
                    approval=row["approval"], attempt=row["attempt"], suite=row["suite"],
                    patch=row.get("patch"), verdict=verdict, measurement=measurement)
        payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        proof = self.base/"signed"
        proof.write_text(json.dumps(dict(reviewer="external", result=data, signature=key.sign(payload).hex())))
        return proof

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.store = self.base / "store"
        tool = self.base / "agy"
        tool.write_text("#!/bin/sh\nexit 1\n")
        tool.chmod(0o700)
        env = patch.dict(os.environ, PATH=str(self.base) + ":/usr/bin:/bin")
        env.start()
        self.addCleanup(env.stop)

    def call(self, *args, code=0):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            result = pilot.main([*args, "--store", str(self.store), "--json"])
        self.assertEqual(result, code)
        return json.loads(output.getvalue())

    def test_first_run_approval_review_and_duplicate(self):
        with self.assertRaises(ValueError):
            self.call("plan", "--task", "clinic", "--task", "exam")
        plan = self.call("plan")
        self.assertFalse(plan["hard_cap"])
        response = json.dumps(dict(files={"reschedule.py": "pass\n"}, evidence=[]))
        with patch.object(pilot, "invoke", return_value=(response, 8)) as invoke:
            with self.assertRaises(SystemExit):
                self.call("run", "--approve", "stale")
            report = self.call("run", "--approve", plan["approval"])
            self.assertFalse(report["strict_eligible"])
            self.assertEqual(report["tokens"], 8)
            self.assertEqual(report["records"][0]["state"], "review")
            with self.assertRaises(ValueError):
                self.call("resume", "--approve", plan["approval"])
            invoke.assert_called_once()
        proof = self.receipt("repair", 12)
        with self.assertRaises(ValueError):
            self.call("review", "--task", "clinic", "--receipt", str(proof), "--approve",
                      plan["approval"], "--verdict", "accepted", "--human-seconds", "12")
        self.call("review", "--task", "clinic", "--receipt", str(proof), "--approve",
                  plan["approval"], "--verdict", "repair", "--human-seconds", "12")
        other = self.call("plan", "--task", "clinic", "--task", "exam")
        self.assertEqual(other["jobs"][0]["attempt"], 2)
        with patch.object(pilot, "invoke", return_value=(response, 50001)) as invoke:
            report = self.call("resume", "--approve", other["approval"], "--task", "clinic",
                               "--task", "exam", code=1)
            invoke.assert_called_once()
            self.assertTrue(report["records"][-1]["over_target"])

    def test_interruption_requires_reconciliation(self):
        plan = self.call("plan")
        with patch.object(pilot, "invoke", side_effect=TimeoutError):
            report = self.call("run", "--approve", plan["approval"], code=1)
        self.assertEqual(report["unknown_usage"], 1)
        with self.assertRaises(ValueError):
            self.call("plan", "--task", "exam")
        receipt = self.receipt("reconciled", 99)
        self.call("reconcile", "--approve", plan["approval"], "--task", "clinic",
                  "--receipt", str(receipt), "--tokens", "99")
        self.assertEqual(self.call("plan")["previous_tokens"], 99)

    def test_frozen_arms_no_hidden_inputs(self):
        self.assertEqual(len(pilot.tasks()), 22)
        with self.assertRaises(ValueError):
            self.call("plan", "--task", "agentc/menu")
        with self.assertRaises(ValueError):
            self.call("plan", "--agent", "claude")
        with self.assertRaises(ValueError):
            self.call("plan", "--agent", "codex", "--task", "baseline/menu")
        with self.assertRaises(ValueError):
            pilot.batch([{"state": "accepted"}], pilot.tasks()[:6], pilot.AGY, 50)

    def test_configure_interactive_priority(self):
        project = self.base / "project"
        project.mkdir()
        subprocess.run([ROOT / "agentc", "hosts", "configure", "--project", project],
                       input="1,2,3\nنعم\n", text=True, check=True, capture_output=True)
        answers = json.loads((project / ".agentc/discovery/answers.json").read_text())
        self.assertEqual(answers["routing"]["allowed"], ["agy", "codex", "opencode"])
