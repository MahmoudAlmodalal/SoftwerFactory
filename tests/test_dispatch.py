import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import planning
import quality
from test_quality_provider import Provider
import runtime
import test_runtime
from test_subscription_runner import Broker, install_hosts
from subscription_runner import SubscriptionRunner


class DispatchTest(unittest.TestCase):
    def prepare(self):
        fixture = test_runtime.RuntimeTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        backlog = planning.schedule({
            "name": "sample", "constraints": "offline",
            "features": [{"id": "F", "title": "edit", "allowed_paths": ["x"],
                          "acceptance": "change x"}],
        })
        backlog["tasks"][1]["token_ceiling"] = 40
        fixture.plan = runtime.from_backlog(
            backlog, plan_id="demo", budget=40, parallel=1, views={"overview": "v1"},
            attempts={"F-build": [{"worker": "codex", "cost": 16, "review_cost": 4},
                                  {"worker": "claude", "cost": 16, "review_cost": 4, "alternative": "retry"}]})
        with self.assertRaisesRegex(ValueError, "combine"):
            manifest = fixture.plan
            runtime.validate(dict(manifest, tasks=[*manifest["tasks"], test_runtime.task("Y", "y")]))
        fixture.approve()
        args = SimpleNamespace(project=fixture.repo, manifest=fixture.file,
                               store=fixture.file.parent / "store", actor="owner", action="run")
        import test_subscription
        runner = test_subscription.Fixture()
        with patch.dict(os.environ, {}, clear=True):
            denied = runtime.runtime(args, runner=runner)
            self.assertEqual(denied["status"], "blocked")
            self.assertEqual(denied["used"], 0)
            self.assertFalse(runner.calls)
            contract = dict(
                developer="dev", evaluator="external", workflow="pilot", risks=[],
                exemptions={}, platform="cli", preview=False, requirements={"F": "change x"},
                cases=[dict(requirement="F", data="private", expected=[201, 409])],
            )
            public = quality.seal(fixture.gate, contract, "broken", "reference", Provider())
            row = fixture.plan["tasks"][0]
            row["acceptance_pin"] = public["acceptance"]
            self.assertFalse(quality.covers_task(fixture.gate, dict(row, acceptance="different")))
            fixture.plan["id"] = "sealed"
            preview = fixture.call("plan")
            fixture.design.authorize("owner", row["id"], row)
            fixture.gate.approve("owner", "run", "sealed", preview["revision"])
        return args, runner, preview["revision"]

    def test_cli_runner_is_revision_bound_and_unknown_does_not_retry(self):
        args, _, revision = self.prepare()
        hosts = install_hosts(args.project.parent)
        broker = Broker()
        with patch.dict(os.environ, {}, clear=True):
            stale = SubscriptionRunner("0" * 64, hosts, broker)
            with self.assertRaises(PermissionError):
                runtime.runtime(args, runner=stale)
            runner = SubscriptionRunner(revision, hosts, broker)
            first = runtime.runtime(args, runner=runner)
            entry = first["tasks"]["F-build"]["history"][0]
            self.assertEqual(entry["status"], "review")
            self.assertIn("+after", Path(entry["patch"]).read_text())
            self.assertEqual((args.project / "x").read_text(), "original")
            (hosts["claude"].profile / "mode").write_text("error")
            args.action = "resume"
            second = runtime.runtime(args, runner=runner, review=lambda key, sha: "repair")
            row = second["tasks"]["F-build"]
            self.assertEqual(row["status"], "unknown")
            self.assertEqual(row["history"][-1]["tokens"], 16)
            self.assertEqual(second["used"], 40)
            self.assertEqual(runtime.runtime(args, runner=runner), second)
            self.assertEqual([g.request.host for g in broker.spent], ["codex", "claude"])

    def test_review_and_repair_share_one_budget(self):
        args, runner, _ = self.prepare()
        with patch.dict(os.environ, {}, clear=True):
            first = runtime.runtime(args, runner=runner)
            row = first["tasks"]["F-build"]
            self.assertEqual(row["status"], "review", row)
            self.assertEqual(row["history"][0]["tokens"], 10)
            args.action = "resume"
            second = runtime.runtime(args, runner=runner, review=lambda key, sha: "repair")
            self.assertEqual(second["used"], 40)
            self.assertEqual(second["tasks"]["F-build"]["status"], "review")
            final = runtime.runtime(args, runner=runner, review=lambda key, sha: "passed")
            self.assertEqual(final["tasks"]["F-build"]["status"], "passed")
            self.assertEqual([c[0][0] for c in runner.calls], ["codex", "claude"])
            self.assertNotIn("retry", runner.calls[0][1]["task"])
            self.assertEqual(runner.calls[1][1]["task"]["retry"], {
                "reason": "independent review requested repair", "alternative": "retry",
            })
