"""Owner handoff from a real Studio run using a pinned synthetic guard."""

import json
import os
import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))

import host_cli
import planning
import quality
import runtime
import studio_permissions
import test_guard
import test_runtime
import test_studio_run
from design_gate import DecisionStore
from policy import Policy
from test_quality_provider import Provider
from test_subscription_runner import install_hosts


class StudioHandoff(unittest.TestCase):
    key = "F-build"

    def setUp(self):
        env = patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        repo = test_runtime.RuntimeTest()
        self.addCleanup(repo.doCleanups)
        repo.setUp()
        studio = test_studio_run.StudioRun()
        studio.root = self.root = repo.repo
        studio.home = self.home = repo.repo.parent
        self.git = repo.git
        backlog = planning.schedule(
            {
                "name": "sample",
                "constraints": "offline",
                "features": [
                    {"id": "F", "title": "edit", "allowed_paths": ["x"], "acceptance": "change x"}
                ],
            }
        )
        backlog["tasks"][1]["token_ceiling"] = 40
        plan = runtime.from_backlog(
            backlog,
            plan_id="draft",
            budget=40,
            parallel=1,
            views={"overview": "v1"},
            attempts={self.key: [{"worker": "codex", "cost": 16, "review_cost": 4}]},
        )
        (task,) = plan["tasks"]
        studio.start(
            [
                {
                    "id": self.key,
                    "kind": "agent",
                    "prompt": task["objective"],
                    "host": "codex",
                    "paths": ["x"],
                    "tokens": 40,
                }
            ],
            budget=40,
        )
        run = studio.settled()
        self.target = {"id": run["id"], "node": self.key}
        scope = run["states"][self.key]["output"]
        plan["id"] = scope["plan"]
        gate = self.gate = Policy(self.home / ".config/agentc/coordinator", self.root)
        gate.configure("studio", "1")
        design = DecisionStore(gate)
        design.review("dev", "reviewer", "overview", "v1", "proof", "options", "verified")
        design.decide("studio", "overview", "v1", "approve")
        contract = {
            "developer": "dev",
            "evaluator": "external",
            "workflow": "pilot",
            "risks": [],
            "exemptions": {},
            "platform": "cli",
            "preview": False,
            "requirements": {"F": "change x"},
            "cases": [{"requirement": "F", "data": "private", "expected": [201, 409]}],
        }
        task["acceptance_pin"] = quality.seal(gate, contract, "broken", "reference", Provider())[
            "acceptance"
        ]
        guard = self.home / "synthetic-guard"
        guard.write_text(test_guard.BACKEND)
        guard.chmod(0o700)
        config = {
            "hosts": {k: asdict(v) for k, v in install_hosts(self.home).items()},
            "guard": {"executable": guard, "sha256": runtime.digest(guard.read_bytes())},
        }
        for name, content in (("hosts.json", config), (scope["manifest"], plan)):
            path = gate.vault / name
            path.write_text(json.dumps(content, default=str))
            path.chmod(0o600)
        _, revision = runtime.revision_for(self.root, plan)
        broker = host_cli.configured(gate, self.root, "studio", plan, revision)
        broker.approve()
        studio.call("resume", id=run["id"])
        review = studio.settled()["states"][self.key]["output"]
        self.assertEqual(review["reason"], "review")
        (lease,) = broker.status()["reservations"]
        broker.reviewed(lease["id"], "passed", 2, patch_sha256=review["sha256"])
        studio.call("resume", id=run["id"])
        self.run_state = studio.settled()
        self.assertEqual(self.run_state["status"], "success", self.run_state)
        self.output = self.run_state["states"][self.key]["output"]

    def handoff(self, action, **data):
        from studio_api import Workspace

        return Workspace(self.root, self.home).request("handoff." + action, {**self.target, **data})

    def test_preview_reproduces_the_reviewed_patch_without_writing_objects(self):
        before = self.git("count-objects")
        preview = self.handoff("preview")
        self.assertEqual(preview["head"], self.git("rev-parse", "HEAD").decode().strip())
        self.assertEqual(preview["files"], ["x"])
        self.assertIn("+after", preview["patch"])
        self.assertEqual(preview["sha256"], self.output["sha256"])
        self.assertEqual(self.git("count-objects"), before)

    def test_confirms_exact_preview_and_rechecks_current_approval(self):
        preview = self.handoff("preview")
        with self.assertRaises(ValueError):
            self.handoff("commit", revision=preview["revision"])
        with self.assertRaises(ValueError):
            self.handoff("commit", revision="stale", confirm=True)
        with self.assertRaises(ValueError):
            self.handoff("preview", patch="+other")
        args = self.confirm(preview)
        self.gate.revoke("studio", "run", self.output["plan"], self.output["revision"])
        with self.assertRaises(PermissionError):
            self.handoff("commit", **args)

    def test_rejects_patch_tampering_and_checkout_drift(self):
        args = self.confirm(self.handoff("preview"))
        proposal = self.gate.vault / ("runtime-" + self.output["plan"]) / "F-build-1.patch"
        raw = proposal.read_bytes()
        proposal.write_bytes(raw.replace(b"+after", b"+wrong"))
        with self.assertRaises(ValueError):
            self.handoff("commit", **args)
        proposal.write_bytes(raw)
        self.git(
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "--allow-empty",
            "-qm",
            "moved",
        )
        with self.assertRaises((PermissionError, ValueError)):
            self.handoff("commit", **args)

    def test_cannot_reuse_receipt_in_another_run(self):
        forged = "123-aaaaaaaaaaaa"
        file = self.gate.vault / ("run-" + forged + ".json")
        file.write_text(json.dumps(dict(self.run_state, id=forged)))
        file.chmod(0o600)
        with self.assertRaises(ValueError):
            self.handoff("preview", id=forged)

    def test_refuses_linked_files_in_project_and_vault(self):
        path = self.root / "x"
        path.rename(self.home / "outside")
        path.symlink_to(self.home / "outside")
        with self.assertRaises(ValueError):
            self.handoff("preview")
        path.unlink()
        (self.home / "outside").rename(path)
        receipt = self.gate.vault / ("runtime-" + self.output["plan"]) / "F-build-1.patch"
        receipt.rename(self.home / "patch")
        receipt.symlink_to(self.home / "patch")
        with self.assertRaises(ValueError):
            self.handoff("preview")

    def confirm(self, preview):
        args = {"revision": preview["revision"], "confirm": True}
        wait = self.handoff("commit", **args)
        self.assertEqual(wait["permission"]["mode"], "each")
        studio_permissions.request(
            self.root,
            self.home,
            "permission.approve",
            {"id": wait["permission"]["id"], "duration": "once"},
        )
        return args

    def test_once_only_detached_commit_preserves_refs_worktree_and_index(self):
        (self.root / "x").write_text("staged")
        self.git("add", "x")
        (self.root / "x").write_text("unstaged")
        hook = self.root / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\ntouch unexpected\nexit 1\n")
        hook.chmod(0o700)
        refs = self.git("show-ref")
        preview = self.handoff("preview")
        args = self.confirm(preview)
        result = self.handoff("commit", **args)
        sha = result["sha"]
        self.assertRegex(sha, r"^[a-f0-9]{40}$")
        self.assertEqual(self.git("rev-parse", sha + "^").decode().strip(), preview["head"])
        self.assertEqual(self.git("rev-parse", sha + "^{tree}").decode().strip(), preview["tree"])
        self.assertEqual(self.git("show", sha + ":x"), b"after")
        self.assertEqual(self.git("show", ":x"), b"staged")
        self.assertEqual((self.root / "x").read_text(), "unstaged")
        self.assertEqual(self.git("show-ref"), refs)
        self.assertFalse((self.root / "unexpected").exists())
        self.assertFalse(self.handoff("commit", **args)["permission"]["allowed"])
