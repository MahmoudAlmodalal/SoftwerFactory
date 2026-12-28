import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import planning
import runtime
import test_runtime


class DispatchTest(unittest.TestCase):
    def test_review_and_repair_share_one_budget(self):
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
        fixture.approve()
        args = SimpleNamespace(project=fixture.repo, manifest=fixture.file,
                               store=fixture.file.parent / "store", actor="owner", action="run")
        import test_subscription
        runner = test_subscription.Fixture()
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
