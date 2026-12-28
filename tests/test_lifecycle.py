"""Offline release rehearsal across real planning, Git, isolated edits and restore.

Reviewers, GitHub and platform checks are fixtures, never live attestations.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/agentc/scripts"
sys.path.insert(0, str(SCRIPTS))

import delivery
import quality
import recovery
import runtime
from design_gate import DecisionStore
from policy import Policy
from test_quality_provider import Provider


class Lifecycle(unittest.TestCase):
    def test_new_and_adopted_project(self):
        for mode in ("new", "existing"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                self.rehearse(mode, Path(tmp))

    def rehearse(self, mode, private):
        project = private / "project"
        project.mkdir()
        if mode == "existing":
            (project / "package.json").write_text('{"dependencies":{"react":"18"}}')
        tool = private / "codex"
        tool.write_text("#!/bin/sh\nexit 1\n")
        tool.chmod(0o700)

        def plan(answers, flag="--plan"):
            return json.loads(subprocess.check_output(
                [sys.executable, "-B", SCRIPTS / "agentc.py", "--project", project,
                 flag, "--input", "-"], input=json.dumps(answers).encode(),
                env={"PATH": str(private), "HOME": str(private)},
            ))

        brief = json.loads((ROOT / "examples/clinic.json").read_text())
        filename = "handover/index.html"
        feature = dict(id="Page", title="Release page", allowed_paths=[filename],
                       acceptance="Initial heading")
        first = plan(dict(brief, mode=mode, preserve="Receipts", diagrams="context",
                          features=[feature], routing={"tokens": 300}))
        self.assertEqual("observed" in first, mode == "existing")
        feature["acceptance"] = "Show Release 2"
        delta = plan({"features": [feature]}, "--preview-plan")
        self.assertEqual(delta["impact"]["affected"], ["Page"])
        updated = plan({"features": [feature]})
        board = updated["phase2"]["backlog"]
        self.assertEqual(board["revision"], delta["phase2"]["backlog"]["revision"])
        self.assertNotEqual(board["revision"], first["phase2"]["backlog"]["revision"])

        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                 "-c", "core.hooksPath=/dev/null", *args], cwd=project, text=True
            ).strip()

        git("init", "-qb", "main")
        (project / "handover").mkdir()
        for name in delivery.SITE_FILES:
            (project / "handover" / name).write_text(name)
        git("add", "handover")
        git("commit", "-qm", "before")
        base = git("rev-parse", "HEAD")
        store = private / "trusted"
        policy = Policy(store, project)
        policy.configure("owner", "v1")
        target = "<h1>Release 2</h1>"

        class SiteFixture(Provider):
            def scenario(self, version, requirement, data):
                if version == "reference":
                    return target
                return git("show", version + ":" + filename)

            def check(self, candidate, name):
                return git("rev-parse", "HEAD") == candidate

        provider = SiteFixture()
        criteria = dict(
            developer="worker", evaluator=provider.identity, platform="web",
            workflow="pilot", risks=[], exemptions={}, preview=False,
            requirements={"Page": feature["acceptance"]},
            cases=[dict(requirement="Page", data="restricted", expected=target)],
        )
        sealed = quality.seal(policy, criteria, base, "reference", provider)
        manifest = runtime.from_backlog(
            board, plan_id="Trial", budget=100, parallel=1,
            attempts={"Page-build": [dict(worker="fixture", cost=10,
                      code=f"open({filename!r}, 'w').write({target!r})")]},
        )
        task = manifest["tasks"][0]
        task["acceptance_pin"] = sealed["acceptance"]
        self.assertNotIn("restricted", json.dumps(manifest))
        args = SimpleNamespace(project=project, action="plan", store=store,
                               actor="owner", manifest=private / "jobs.json")
        args.manifest.write_text(json.dumps(manifest))
        revision = runtime.runtime(args)["revision"]
        args.action = "run"
        self.assertEqual(runtime.runtime(args)["status"], "blocked")
        decisions = DecisionStore(policy)
        view = updated["design_contracts"]["context"]
        findings = dict.fromkeys(("risk", "evidence", "improvement", "verification",
                                  "disposition", "cost", "performance", "security",
                                  "maintenance"), "local rehearsal")
        decisions.review_contract("worker", "reader", view, findings)
        decisions.decide("owner", "context", view["revision"], "approve")
        decisions.authorize("owner", task["id"], task)
        policy.approve("owner", "run", manifest["id"], revision)
        result = runtime.runtime(args)["tasks"][task["id"]]
        self.assertEqual(result["status"], "passed", result)
        self.assertEqual((project / filename).read_text(), "index.html")
        git("switch", "-qc", "staging")
        git("apply", "--index", result["history"][0]["patch"])
        git("commit", "-qm", "feat: show release heading")
        head = git("rev-parse", "HEAD")
        git("switch", "-q", "main")
        git("merge", "--no-ff", "-qm", "candidate", "staging")
        candidate = git("rev-parse", "HEAD")
        pins = dict(base=base, head=head, candidate=candidate, policy="v1",
                    acceptance=sealed["acceptance"])
        provider.revision = pins
        gates = quality.verify(policy, pins, 1, provider)
        self.assertTrue(gates["merge_allowed"])
        restore = recovery.rehearse(policy, "owner", "CREATE TABLE new_table(id);")

        def staging(package):
            self.assertEqual(json.loads(package)["files"]["index.html"], target)
            return dict(release=delivery.digest(package),
                        checks=dict.fromkeys(delivery.CHECKS, "passed"))

        package = delivery.stage(project, 2, gates, restore, staging)
        release = delivery.digest(package)
        policy.approve("owner", "deploy", "test", release)

        def merge(rev):
            return dict(merged=candidate, parents=git("show", "-s", "--format=%P",
                        candidate).split(), version=2)

        with self.assertRaises(ConnectionError):
            delivery.Target(policy).deploy("owner", package, merge, interrupt=True)
        receipt = delivery.Target(policy).deploy("owner", package, lambda _: self.fail("duplicate"))
        self.assertEqual(receipt["health"], "passed")
        delivery.install(package, release, private / "clean")
        self.assertEqual((private / "clean/index.html").read_text(), target)
