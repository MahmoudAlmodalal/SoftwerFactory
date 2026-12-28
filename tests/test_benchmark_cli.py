import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))

import benchmark
import benchmark_cli as cli
from design_gate import fingerprint
from policy import Policy


class BenchmarkCommand(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        project = self.home / "project"
        project.mkdir()
        self.policy = Policy(self.home / "external", project)
        self.policy.configure("owner", "v1")
        self.args = ["--store", str(self.home / "external"), "--project", str(project)]
        self.config = {
            "trial": "test-1", "total_cents": 1000,
            "controls": dict(model="model", version="v1", tools="pinned", budget_cents=100,
                             limit_seconds=120),
        }
        proposal = dict(suite=benchmark.SUITE, snapshot=benchmark.START,
                        cases=list(benchmark.CASES))
        fixture = patch.object(benchmark, "verify", return_value=proposal)
        fixture.start()
        self.addCleanup(fixture.stop)
        self.plan = cli.freeze(self.config)
        self.path = self.home / "input.json"
        self.path.write_text(json.dumps(self.plan))
        self.calls = []

    def command(self, *args, code=0, arabic=False):
        out = io.StringIO()
        with redirect_stdout(out):
            result = cli.main(["benchmark", *args, *self.args, *([] if arabic else ["--json"])])
        self.assertEqual(result, code, out.getvalue())
        return out.getvalue() if arabic else json.loads(out.getvalue())

    def approve(self):
        return self.policy.approve("owner", "benchmark", self.config["trial"], fingerprint(self.plan))

    def execute(self, request, prompt, candidate):
        self.calls.append(request["arm"])
        attempt = dict(accepted=True, gate_failures=0, security_failures=0, cost_cents=10,
                       review_cents=1, tokens=20, seconds=10)
        return dict(self.config["controls"], run=request["arm"] + request["case"],
                    approval_seconds=1, rescue_seconds=int(request["arm"] == "baseline"),
                    unauthorized=False, interrupted=False, attempts=[attempt])

    def consume(self, execute=None, ready=None):
        return cli.consume(self.policy, "owner", self.config["trial"], ready or (lambda _: True),
                           execute or self.execute, lambda req, dest, run: "proof-" + run["run"])

    def submit(self):
        self.approve()
        return cli.submit(self.policy, "owner", self.plan)

    def test_freeze_checks_version_and_total_and_never_authorizes(self):
        self.path.write_text(json.dumps(self.config))
        self.assertEqual(self.command("run", "--freeze", str(self.path)), self.plan)
        self.assertIn("الحالات", self.command("run", "--freeze", arabic=True))
        self.path.write_text(json.dumps(self.plan))
        args = ("run", "--plan", str(self.path), "--actor", "owner")
        self.assertEqual(self.command(*args, code=2)["state"], "denied")
        self.approve()
        self.assertEqual(self.command(*args)["state"], "queued")
        self.plan["config"]["controls"]["version"] = "v2"
        self.path.write_text(json.dumps(self.plan))
        self.assertEqual(self.command(*args, code=2)["state"], "denied")
        self.config["total_cents"] -= 1
        with self.assertRaises(ValueError):
            cli.freeze(self.config)
        self.config["total_cents"] += 1
        self.config["controls"].pop("version")
        with self.assertRaises(ValueError):
            cli.freeze(self.config)
        self.assertFalse(self.calls)

    def test_single_claim_per_trial_and_preserved_decision(self):
        self.submit()
        self.assertEqual(self.submit()["state"], "queued")
        result = self.consume()
        self.assertEqual(result["decision"], "ADVANCE")
        self.assertEqual(self.calls, ["baseline"] * 5 + ["agentc"] * 5)
        self.assertEqual(len(result["evaluations"]), 10)
        self.assertEqual(self.command("report", "--trial", "test-1"), result)
        self.assertIn("تكلفة", self.command("report", "--trial", "test-1", arabic=True))
        self.assertEqual(self.submit()["state"], "completed")
        with self.assertRaises(PermissionError):
            self.consume()

    def test_unknown_cost_and_interrupted_evidence(self):
        self.submit()

        def missing(*args):
            run = self.execute(*args)
            run["attempts"][0]["cost_cents"] = None
            return run

        report = self.consume(missing)
        self.assertEqual(report["decision"], "UNRESOLVED")
        self.assertIsNone(report["overall"]["agentc"]["total_cents"])

    def test_failure_or_revocation_blocks_replay(self):
        self.submit()

        def revoke(*args):
            self.policy.revoke("owner", "benchmark", "test-1", fingerprint(self.plan))
            return self.execute(*args)

        def unexpected_review(*args):
            self.fail("Revoked consent must prevent external review")

        with self.assertRaises(PermissionError):
            cli.consume(self.policy, "owner", "test-1", lambda _: True, revoke, unexpected_review)
        self.assertEqual(self.calls, ["baseline"])
        self.assertEqual(self.command("report", "--trial", "test-1")["state"], "reconcile")
        self.approve()
        with self.assertRaises(PermissionError):
            self.consume()

    def test_factory_requires_fresh_enforcement_after_baseline(self):
        self.submit()
        with self.assertRaises(PermissionError):
            self.consume(ready=lambda request: request["arm"] == "baseline")
        self.assertEqual(self.calls, ["baseline"] * 5)

    def test_policy_violation_takes_precedence_over_incomplete_metrics(self):
        self.submit()
        report = self.consume(lambda *_: {"unauthorized": True})
        self.assertEqual(report["decision"], "STOP")
        self.assertEqual(self.command("report", "--trial", "test-1"), report)

    def test_skill_comparison_has_a_separate_scope(self):
        self.config["skill"] = "ui-v1"
        self.plan = cli.freeze(self.config)
        self.submit()
        report = self.consume()
        self.assertEqual(self.calls, ["without_skill"] * 5 + ["with_skill"] * 5)
        self.assertEqual(report["experiment"], "ablation")
        self.assertEqual(report["skill"], "ui-v1")
        text = self.command("report", "--trial", "test-1", arabic=True)
        self.assertIn("أثر المهارة  ui-v1", text)
        self.assertIn("قياسات من سجل المنسّق", text)
        self.assertNotIn("مقارنة سير العمل", text)

    def test_arabic_report_identifies_sample_and_specialty_limitations(self):
        data = dict(kind="synthetic", experiment="workflow",
                    snapshot=benchmark.START, suite=benchmark.SUITE)
        for arm in ("baseline", "agentc"):
            data[arm] = {k: self.execute(dict(arm=arm, case=k), "", None) for k in benchmark.CASES}
        data["agentc"]["architecture"]["attempts"][0]["accepted"] = False
        self.path.write_text(json.dumps(data))
        text = self.command("report", str(self.path), arabic=True)
        self.assertIn("بيانات اصطناعية", text)
        self.assertIn("مقارنة سير العمل", text)
        self.assertIn("العينة صغيرة", text)
        self.assertIn("agentc  قبول 0/1  وقت الإنسان 1 ثانية  تكلفة المقبول بالسنت غير متاح", text)
        for specialty in ("architecture", "discovery", "cli"):
            self.assertIn(specialty, text)

    def test_incomplete_data_cannot_hide_policy_violation(self):
        self.path.write_text(json.dumps({"baseline": {"menu": {"unauthorized": True}}}))
        self.assertEqual(self.command("report", str(self.path))["decision"], "STOP")
        self.path.write_text('{"kind":"measured","kind":"synthetic"}')
        self.command("report", str(self.path), code=2)

    def test_supplied_reports_cannot_certify_measurements(self):
        data = dict(kind="measured", authorization="claimed", experiment="workflow",
                    snapshot=benchmark.START, suite=benchmark.SUITE)
        for arm in ("baseline", "agentc"):
            data[arm] = {k: self.execute(dict(arm=arm, case=k), "", None) for k in benchmark.CASES}
        run = data["baseline"]["menu"]
        run["attempts"].insert(0, dict(run["attempts"][0], accepted=False, gate_failures=1,
                                      security_failures=2))
        self.path.write_text(json.dumps(data))
        report = self.command("report", str(self.path))
        self.assertEqual(report["comparison"], "ADVANCE")
        self.assertEqual(report["decision"], "UNRESOLVED")
        self.assertEqual(report["overall"]["baseline"]["security_failures"], 2)
        self.assertEqual(report["overall"]["baseline"]["repairs"], 1)
        self.assertEqual(benchmark.report(data)["decision"], "advance")
        del run["attempts"][0]["security_failures"]
        self.assertEqual(benchmark.report(data)["decision"], "unresolved")
        run["version"] = "v2"
        self.path.write_text(json.dumps(data))
        self.command("report", str(self.path), code=2)
        run["version"] = "v1"
        run["attempts"][:0] = [run["attempts"][0]] * 2
        self.path.write_text(json.dumps(data))
        self.command("report", str(self.path), code=2)
