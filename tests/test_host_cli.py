"""No paid credentials. Simulate a separately pinned guard in an actual process."""

import hashlib
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import test_dispatch
import test_guard
import test_runtime
from test_subscription_runner import install_hosts

import host_cli
import runtime
from policy import Policy


def invoke(*args, code=0):
    result = io.StringIO()
    with redirect_stdout(result):
        actual = host_cli.main([*map(str, args), "--json"])
    if actual != code:
        raise AssertionError((actual, result.getvalue()))
    return json.loads(result.getvalue())


class HostCLI(unittest.TestCase):
    def setUp(self):
        fixture = test_dispatch.DispatchTest()
        self.addCleanup(fixture.doCleanups)
        args, _, self.revision = fixture.prepare()
        self.args = args
        self.policy = Policy(args.store, args.project)
        self.root = args.project.parent
        self.hosts = install_hosts(self.root)
        self.launcher = self.root / "launcher"
        self.launcher.write_text(test_guard.BACKEND)
        self.launcher.chmod(0o700)
        self.file = self.policy.vault / "hosts.json"
        self.plan = json.loads(args.manifest.read_text())
        self.options = ["--project", args.project, "--store", args.store,
                        "--actor", args.actor, "--manifest", args.manifest]
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def configure(self):
        config = dict(hosts={k: asdict(v) for k, v in self.hosts.items()},
                      guard=dict(executable=self.launcher,
                                 sha256=hashlib.sha256(self.launcher.read_bytes()).hexdigest()))
        self.file.write_text(json.dumps(config, default=str))
        self.file.chmod(0o600)
        self.args.manifest.write_text(json.dumps(self.plan))
        _, self.revision = runtime.revision_for(self.args.project, self.plan)
        self.broker = host_cli.configured(self.policy, self.args.project, "owner",
                                          self.plan, self.revision)
        self.broker.approve()

    def test_only_approved_pins_can_even_probe(self):
        self.configure()
        with patch("guard.LocalGuard.inspect", side_effect=AssertionError):
            self.assertFalse(invoke("hosts", "status")["ready"])
            invoke("resume", *self.options, code=1)
            with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sensitive"}):
                self.assertEqual(invoke("run", *self.options, code=1)["reason"], "ambiguous_billing")
            data = json.loads(self.file.read_text())
            data["guard"]["sha256"] = "a"*64
            self.file.write_text(json.dumps(data))
            invoke("hosts", "status", *self.options, code=1)
            invoke("run", *self.options, code=1)
            self.assertEqual(self.broker.status()["reservations"], [])

    def test_bound_status_no_send_and_incomplete_guarantees_block(self):
        self.configure()
        report = invoke("hosts", "status", *self.options)
        self.assertTrue(report["ready"])
        self.assertNotIn("synthetic", json.dumps(report))
        self.assertNotIn(str(self.root), json.dumps(report))
        (self.hosts["codex"].profile / "mode").write_text("cap")
        failed = invoke("run", *self.options, code=1)
        self.assertEqual(failed["tasks"]["F-build"]["reason"], "missing_cap")
        self.assertFalse(self.broker.status()["reservations"])

    def test_resume_uses_reviewed_digest_without_double_charge(self):
        self.configure()
        first = invoke("run", *self.options)
        self.assertEqual(first["state"], "review")
        self.assertEqual(first["used"], 14)
        self.assertEqual(invoke("resume", *self.options), first)
        key = self.broker.status()["reservations"][0]["id"]
        digest = first["tasks"]["F-build"]["sha256"]
        self.assertTrue(self.broker.reviewed(key, "passed", 2, patch_sha256=digest))
        self.assertIsNone(self.broker.review_verdict("F-build", "0"*64))
        final = invoke("resume", *self.options)
        self.assertEqual(final["state"], "passed")
        self.assertEqual(final["used"], 12)
        self.assertEqual(invoke("resume", *self.options), final)
        self.assertEqual(len(self.broker.status()["reservations"]), 1)
        self.policy.revoke("owner", "run", self.plan["id"], self.revision)
        invoke("resume", *self.options, code=1)

    def test_creation_and_edit_proposed_together_without_mutating_project(self):
        t = self.plan["tasks"][0]
        t["paths"] = t["allowed_paths"] = t["scope"] = ["x", "src/new.py"]
        t["attempts"][0]["timeout"] = 4
        self.launcher.write_text(test_guard.BACKEND.replace(
            'assert prompt["context"] == {"x":"original"}',
            'assert prompt["context"] == {"x":"original","src/new.py":None}\n'
            '    assert req["timeout_seconds"] == 4'
        ).replace('files={"x":"after"}', 'files={"x":"after","src/new.py":"print(42)"}'))
        self.configure()
        self.assertEqual(invoke("run", *self.options)["state"], "review")
        runtime_dir = self.policy.vault / ("runtime-" + self.plan["id"])
        diff = (runtime_dir / "F-build-1.patch").read_text()
        self.assertIn("--- /dev/null\n+++ b/src/new.py", diff)
        self.assertIn("+print(42)", diff)
        self.assertIn("+after", diff)
        self.assertEqual((self.args.project / "x").read_text(), "original")
        self.assertFalse((self.args.project / "src").exists())

    def test_offline_fixture_is_still_subject_to_approval(self):
        fixture = test_runtime.RuntimeTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.file.write_text(json.dumps(fixture.plan))
        options = fixture.cmd[2:]
        invoke("run", *options, code=1)
        fixture.approve()
        first = invoke("run", *options)
        self.assertEqual(first["state"], "passed")
        self.assertEqual(invoke("resume", *options), first)

    def test_no_override_via_project_or_linked_config(self):
        self.configure()
        moved = self.args.project / "hosts.json"
        self.file.rename(moved)
        with patch("guard.LocalGuard.inspect", side_effect=AssertionError):
            invoke("run", *self.options, code=1)
            self.file.symlink_to(moved)
            invoke("run", *self.options, code=1)
        self.assertFalse(self.broker.status()["reservations"])

    def test_guard_rejects_unscoped_addition_and_counts_measured_usage(self):
        self.launcher.write_text(test_guard.BACKEND.replace(
            'files={"x":"after"}', 'files={"src/other":"unauthorized"}'))
        self.configure()
        result = invoke("run", *self.options, code=1)
        self.assertEqual(result["tasks"]["F-build"]["state"], "blocked")
        self.assertEqual(result["used"], 10)
        self.assertFalse((self.args.project / "src").exists())

    def test_interrupted_response_keeps_reservation_on_resume(self):
        self.configure()
        (self.hosts["codex"].profile / "mode").write_text("incomplete")
        first = invoke("run", *self.options, code=1)
        self.assertEqual(first["budget"]["held"], 20)
        self.assertEqual(first["tasks"]["F-build"]["state"], "unknown")
        self.assertEqual(invoke("resume", *self.options, code=1), first)
        self.assertEqual(len(self.broker.status()["reservations"]), 1)
