"""Disposable Git objects, a synthetic guard, real isolated checks, no remote writes."""

import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_dispatch
from test_guard import install_guard
from test_subscription_runner import install_hosts
from test_tracker_integration import CandidateRemote
from broker import LocalBroker
from handoff import Handoff
from policy import Policy
from quality_provider import LocalProvider
import quality
import runtime
import tracker


class HandoffTest(unittest.TestCase):
    task = "F-build"

    def setUp(self):
        fixture = test_dispatch.DispatchTest()
        self.addCleanup(fixture.doCleanups)
        self.args, _, _ = fixture.prepare()
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        root = self.args.project.parent
        self.remote = CandidateRemote(self.args.project)
        self.addCleanup(self.remote.close)
        self.flow = tracker.Tracker(root / "tracker", self.remote,
                                    checks=dict.fromkeys(tracker.GATES, 17))
        self.flow.sync(self.task, "Change x")
        self.flow.start(self.task, "feat")
        self.gate = Policy(self.args.store, self.args.project)
        self.plan = json.loads(self.args.manifest.read_text())

        # Freeze acceptance against actual failing/passing Git snapshots before dispatch.
        git = self.remote.git
        before = self.remote.refs["staging"]
        blob = git("hash-object", "-w", "--stdin", data=b"after")
        git("update-index", "--add", "--cacheinfo", "100644", blob, "x")
        ref = git("commit-tree", git("write-tree"), "-p", before, "-m", "reference")
        contract = dict(
            developer="worker", evaluator="external", workflow="pilot", risks=[],
            exemptions={}, platform="cli", preview=False, requirements={"F": "change x"},
            cases=[dict(requirement="F", data="x", expected="after")],
        )
        pin = quality.seal(self.gate, contract, before, ref, self.provider())["acceptance"]
        self.plan["tasks"][0]["acceptance_pin"] = pin
        self.args.manifest.write_text(json.dumps(self.plan))
        revision = runtime.runtime(SimpleNamespace(**dict(vars(self.args), action="plan")))["revision"]
        self.broker = LocalBroker(self.gate, "owner", self.plan, revision,
                                  install_hosts(root), install_guard(root))
        self.broker.approve()
        self.bridge = Handoff(self.args, self.broker, self.flow)
        self.first = runtime.runtime(self.args, broker=self.broker)
        self.assertEqual(self.first["tasks"][self.task]["status"], "review", self.first)

    def provider(self, fixture=False, review=True):
        # Synthetic one-file CLI contract, with independent checks against actual Git bytes.
        argv = ["/usr/bin/python3", "-I", "-S", "-c", "assert open('x','rb').read()==b'after'"]
        checks = {name: argv for names in quality.CHECKS.values() for name in names}
        checks["command"] = argv

        def reviewer(revision, role, requirements):
            return dict(revision=revision, role=role, session="peer", verdict="approved", findings=[])

        return LocalProvider(self.remote.gitdir, "external", lambda: self.bridge.current(self.task),
                             checks, lambda files, req, key: files[key].decode(),
                             reviewer if review else None, fixture_only=fixture)

    def accept(self):
        self.args.action = "resume"
        result = runtime.runtime(self.args, broker=self.broker, review=lambda *_: "passed")
        self.assertEqual(result["tasks"][self.task]["status"], "passed")

    def submit(self):
        return self.bridge.submit(self.task, scope="Change x", evidence="Reviewed locally",
                                  risks="Text only", missing="Five candidate checks")

    def test_approved_proposal_through_five_checks_and_replay(self):
        with self.assertRaises(tracker.Blocked):
            self.submit()
        self.accept()
        self.submit()
        revision = self.bridge.current(self.task)
        self.assertEqual(revision["policy"], "1")
        self.assertEqual(revision["head"], self.remote.submissions[0])
        self.assertEqual((self.args.project / "x").read_text(), "original")
        self.assertEqual(self.broker.status()["budget"]["spent"], 14)
        provider = self.provider()
        self.remote.interrupt.add("publish")
        with self.assertRaises(TimeoutError):
            self.bridge.verify(self.task, provider, publish=True)
        report = self.bridge.verify(self.task, provider, publish=True)
        self.assertEqual(report["status"], "passed", report)
        checks = self.remote.checks[revision["candidate"]]
        self.assertEqual({r["name"] for r in checks}, tracker.GATES)
        self.assertEqual(len(checks), 5)
        self.assertEqual(self.remote.merges, [])

    def test_missing_review_and_fixture_cannot_authorize(self):
        self.accept()
        self.submit()
        report = self.bridge.verify(self.task, self.provider(review=False))
        self.assertFalse(report["merge_allowed"])
        self.assertEqual(report["gates"]["acceptance"], "failed")
        self.assertEqual(report["gates"]["code"], "passed")
        self.assertFalse(self.bridge.verify(self.task, self.provider(fixture=True))["merge_allowed"])
        with self.assertRaises(tracker.Blocked):
            self.bridge.verify(self.task, self.provider(fixture=True), publish=True)
        self.assertFalse(self.remote.checks)

    def test_rejected_after_revocation_or_guard_replacement(self):
        self.accept()
        guard = self.broker.guard
        self.broker.guard = None
        with self.assertRaises(PermissionError):
            self.submit()
        self.broker.guard = guard
        self.gate.revoke("owner", "run", self.plan["id"], self.broker.revision)
        with self.assertRaises(tracker.Blocked):
            self.submit()
        self.assertFalse(self.remote.submissions)

    def test_rewriting_both_patch_and_checkpoint_does_not_transfer_review(self):
        self.accept()
        path = self.gate.vault / ("runtime-" + self.plan["id"]) / "state.json"
        state = json.loads(path.read_text())
        row = state["tasks"][self.task]["history"][-1]
        proposal = Path(row["patch"])
        proposal.write_bytes(proposal.read_bytes().replace(b"+after", b"+unauthorized"))
        row["sha256"] = runtime.digest(proposal.read_bytes())
        path.write_text(json.dumps(state))
        with self.assertRaises(PermissionError):
            self.submit()
        self.assertFalse(self.remote.submissions)

    def test_older_ledger_does_not_gain_review_evidence_on_upgrade(self):
        self.accept()
        # Reproduce the v1 accounting data, which carried no reviewed patch pin.
        with self.gate._connect() as db:
            db.execute("UPDATE broker_schema SET version=1")
            db.execute("ALTER TABLE leases DROP COLUMN reviewed_patch")
        upgraded = LocalBroker(self.gate, "owner", self.plan, self.broker.revision,
                               self.broker.hosts, self.broker.guard)
        self.assertEqual(upgraded.status()["budget"]["spent"], 14)
        self.bridge = Handoff(self.args, upgraded, self.flow)
        with self.assertRaises(PermissionError):
            self.submit()
        self.assertFalse(self.remote.submissions)
