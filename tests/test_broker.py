import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import test_dispatch
from test_subscription_runner import install_hosts
from broker import LocalBroker, Proof
from policy import Policy
from subscription_runner import Request, SubscriptionRunner
import runtime


class Guard:
    """Only for credential-free synthetic processes in this test."""
    def __init__(self):
        self.changes = {}
        self.calls = []

    def inspect(self, host, target, tokens):
        return replace(Proof(target.account, "subscription", True, True, True, True),
                       **self.changes.get(host, {}))

    def permit(self, lease):
        self.calls.append(lease.identifier)
        return True


class BrokerTest(unittest.TestCase):
    def setUp(self):
        fixture = test_dispatch.DispatchTest()
        self.addCleanup(fixture.doCleanups)
        self.args, _, self.revision = fixture.prepare()
        self.gate = Policy(self.args.store, self.args.project)
        self.plan = json.loads(self.args.manifest.read_text())
        self.hosts = install_hosts(self.args.project.parent)
        self.guard = Guard()
        self.broker = self.make()
        self.broker.approve()
        self.req = Request(self.revision, "F-build", "codex", self.hosts["codex"], "a"*64, 16)
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def make(self):
        return LocalBroker(self.gate, "owner", self.plan, self.revision, self.hosts, self.guard)

    def run_plan(self, review=None):
        return runtime.runtime(self.args, broker=self.broker, review=review)

    def test_ledger_integrated_with_review_repair_and_restart(self):
        first = self.run_plan()
        self.assertEqual(first["tasks"]["F-build"]["status"], "review", first)
        self.assertEqual(first["used"], 14)
        self.assertEqual(self.broker.status()["budget"],
                         dict(ceiling=40, held=4, spent=10, available=26))
        self.args.action = "resume"
        self.broker = self.make()
        second = self.run_plan(lambda *_: {"verdict": "repair", "tokens": 2})
        self.assertEqual(second["used"], 29)
        final = self.run_plan(lambda *_: "passed")
        self.assertEqual(final["tasks"]["F-build"]["status"], "passed")
        self.assertEqual(self.broker.status()["budget"]["spent"], 29)
        self.assertEqual(self.broker.status()["budget"]["held"], 0)
        self.assertEqual(len(self.guard.calls), 2)
        with self.assertRaises(PermissionError):
            runtime.runtime(self.args, runner=SubscriptionRunner(
                self.revision, self.hosts, object()))

    def test_exhaustion_switches_only_to_approved_alternative(self):
        self.guard.changes["codex"] = {"available": False}
        result = self.run_plan()
        row = result["tasks"]["F-build"]
        self.assertEqual(row["status"], "review", result)
        self.assertEqual([r["worker"] for r in row["history"]], ["codex", "claude"])
        self.assertEqual(row["used"], 17)
        self.assertEqual(len(self.guard.calls), 1)

    def test_no_enforcement_no_execution(self):
        self.broker.guard = None
        result = self.run_plan()
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["used"], 0)
        self.assertEqual(self.broker.status()["reservations"], [])
        self.broker.guard = self.guard
        for change in ({"auth":"api"}, {"isolated": False}, {"bounded": 1},
                       {"account":"different"}, {"confirmed":False}):
            self.guard.changes["codex"] = change
            self.assertEqual(self.run_plan()["status"], "blocked")
        self.assertFalse(self.guard.calls)

    def test_race_one_lease_and_one_redemption_across_connections(self):
        def reserve(_):
            try:
                return self.make().reserve(self.req)
            except PermissionError:
                return None
        with ThreadPoolExecutor(4) as pool:
            leases = list(filter(None, pool.map(reserve, range(8))))
            self.assertEqual(len(leases), 1)
            self.assertEqual(sum(pool.map(self.broker.consume, leases*8)), 1)
        self.assertEqual(len(self.guard.calls), 1)
        self.assertFalse(self.make().consume(leases[0]))
        self.assertFalse(self.make().release(leases[0].identifier))
        self.assertTrue(self.broker.settle(leases[0].identifier, "blocked", 9))
        self.assertFalse(self.broker.settle(leases[0].identifier, "blocked", 1))
        self.assertEqual(self.broker.status()["budget"]["spent"], 9)

    def test_denied_or_expired_grants(self):
        for change in ({"tokens": 17}, {"attempt": 4}, {"host": "claude"},
                       {"revision": "d"*64}, {"task":"other"}):
            with self.assertRaises(PermissionError):
                self.broker.reserve(replace(self.req, **change))
        lease = self.broker.reserve(self.req)
        self.assertFalse(self.broker.consume(replace(lease, request=replace(
            self.req, prompt_sha256="b"*64))))
        self.gate.revoke("owner", "run", self.plan["id"], self.revision)
        self.assertFalse(self.broker.consume(lease))
        self.assertFalse(self.guard.calls)
        with patch("broker.time.time", return_value=9999999999):
            self.assertEqual(self.broker.status()["budget"]["held"], 0)
        self.assertEqual(self.broker.status()["history"][-1]["event"], "expired")

    def test_unconfirmed_failure_pauses_until_evidence(self):
        (self.hosts["codex"].profile / "mode").write_text("error")
        result = self.run_plan()
        self.assertEqual(result["tasks"]["F-build"]["status"], "unknown")
        self.args.action = "resume"
        self.assertEqual(self.run_plan()["used"], 20)
        self.assertEqual(len(self.guard.calls), 1)
        key = self.guard.calls[0]
        self.assertFalse(self.broker.reconcile(key, lambda _: {}))
        self.assertTrue(self.make().reconcile(key, lambda k: dict(id=k, final=True, tokens=7)))
        after = self.run_plan()
        self.assertEqual(after["used"], 7)
        self.assertEqual(after["tasks"]["F-build"]["status"], "blocked")
        self.assertEqual(len(self.guard.calls), 1)

    def test_isolated_projects_and_redaction(self):
        self.broker.reserve(self.req)
        other = self.args.project.parent / "other"
        other.mkdir()
        gate = Policy(self.args.store, other)
        fresh = LocalBroker(gate, "owner", self.plan, self.revision, self.hosts, self.guard)
        self.assertEqual(fresh.status()["reservations"], [])
        with self.assertRaises(PermissionError):
            fresh.reserve(self.req)
        report = json.dumps(self.broker.status())
        for value in ("synthetic", "original", self.req.prompt_sha256, str(other.parent)):
            self.assertNotIn(value, report)

    def test_concurrent_distinct_tasks_cannot_overspend_project(self):
        self.plan["budget"] = 30
        self.plan["tasks"].append(dict(self.plan["tasks"][0], id="second"))
        self.broker = self.make()
        self.broker.approve()

        def try_reserve(request):
            try:
                return self.make().reserve(request)
            except PermissionError:
                return None

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(try_reserve, [self.req, replace(self.req, task="second")]))
        self.assertEqual(len(list(filter(None, results))), 1)
        self.assertEqual(self.broker.status()["budget"]["available"], 10)
        grant = next(x for x in results if x)
        self.assertTrue(self.broker.release(grant.identifier))
        self.assertFalse(self.broker.consume(grant))
        self.assertEqual(self.broker.status()["budget"]["available"], 30)

    def test_task_budget_includes_past_attempt_and_review(self):
        self.plan["tasks"][0]["budget"] = 30
        self.broker = self.make()
        self.broker.approve()
        lease = self.broker.reserve(self.req)
        self.assertTrue(self.broker.consume(lease))
        self.broker.settle(lease.identifier, "review", 10)
        self.broker.reviewed(lease.identifier, "repair")
        with self.assertRaisesRegex(PermissionError, "Budget"):
            self.broker.reserve(replace(self.req, attempt=2, host="claude",
                                        target=self.hosts["claude"]))

    def test_after_consume_never_expires_and_overrun_is_held(self):
        grant = self.broker.reserve(self.req)
        self.assertTrue(self.broker.consume(grant))
        with patch("broker.time.time", return_value=9999999999):
            self.assertEqual(self.make().status()["budget"]["held"], 20)
        self.broker.settle(grant.identifier, "review", 99)
        self.assertEqual(self.make().status()["reservations"][0]["state"], "unknown")
        self.assertFalse(self.broker.release(grant.identifier))
        self.assertTrue(self.broker.reconcile(
            grant.identifier, lambda key: dict(id=key, final=True, tokens=99)))
        self.assertEqual(self.broker.status()["budget"]["available"], 0)

    def test_cli_reports_in_arabic_and_json(self):
        self.run_plan()
        script = Path(__file__).resolve().parents[1] / "agentc"
        cmd = [str(script), "broker", "--store", str(self.args.store),
               "--project", str(self.args.project)]
        env = {"PATH": str(Path(sys.executable).parent)+":/usr/bin:/bin"}
        for report in ("doctor", "accounts", "status", "budget", "history", "reservations"):
            raw = subprocess.check_output([*cmd, report, "--json"], env=env, text=True)
            self.assertTrue(json.loads(raw))
            self.assertNotIn("synthetic", raw)
        self.assertIn("المحجوز", subprocess.check_output([*cmd, "budget"], env=env, text=True))

    def test_owner_and_target_changes_require_approval(self):
        other = LocalBroker(self.gate, "dev", self.plan, self.revision, self.hosts, self.guard)
        with self.assertRaises(PermissionError):
            other.approve()
        self.hosts["codex"] = replace(self.hosts["codex"], account="other")
        with self.assertRaises(PermissionError):
            self.make().reserve(replace(self.req, target=self.hosts["codex"]))
        self.gate.configure("owner", "new")
        with self.assertRaises(PermissionError):
            self.broker.reserve(self.req)

    def test_crash_before_and_after_redemption(self):
        grant = self.broker.reserve(self.req)
        state = dict(revision=self.revision, tasks={"F-build": dict(
            status="unknown", history=[{}])})
        runtime.sync_ledger(self.broker, state, recover=True)
        self.assertEqual(state["used"], 0)
        self.assertFalse(self.broker.consume(grant))
        grant = self.broker.reserve(replace(self.req, attempt=2, host="claude",
                                             target=self.hosts["claude"]))
        self.assertTrue(self.broker.consume(grant))
        row = state["tasks"]["F-build"]
        row["history"].append({})
        row["status"] = "unknown"
        runtime.sync_ledger(self.make(), state, recover=True)
        self.assertEqual(state["used"], 20)
        self.assertEqual(self.broker.status()["reservations"][-1]["state"], "unknown")
        self.assertFalse(self.broker.consume(grant))

    def test_out_of_scope_response_still_charged(self):
        (self.hosts["codex"].profile / "mode").write_text("escape")
        result = self.run_plan()
        self.assertEqual(result["tasks"]["F-build"]["status"], "blocked")
        self.assertEqual(result["used"], 10)
        self.assertEqual(self.broker.status()["budget"]["held"], 0)
