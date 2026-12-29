import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_quality_integration
import test_tracker
from policy import Policy
import quality
import quality_cli
import tracker


def invoke(argv, code=0):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        status = quality_cli.main([str(x) for x in argv] + ["--json"])
    if status != code:
        raise AssertionError((status, output.getvalue()))
    return json.loads(output.getvalue())


class StatusTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        base = Path(root.name)
        self.project = base / "project"
        self.project.mkdir()
        self.flow = tracker.Tracker(base / "tracker", test_tracker.Remote())
        self.flow.sync("T1", "private issue title")
        self.flow.start("T1", "fix")
        self.flow.api.refs["fix/T1"] = "h"
        self.row = self.flow.pull("T1", "fix", scope="private scope", evidence="private",
                                  risks="none", missing="checks")
        self.args = ["github", "status", "--project", self.project,
                     "--state", self.flow.root, "--repo", "org/demo", "--project-id", "P1"]

    def test_cached_status_redacts_and_requires_matching_scope(self):
        self.flow.offline("T1", "closed")
        with patch("subprocess.run") as run:
            result = invoke(self.args)
            self.assertEqual(result["mode"], "cached")
            self.assertNotIn("private", str(result))
            row, = result["tasks"]
            self.assertEqual((row["issue"], row["branch"], row["pr"], row["pending"]),
                             (7, "fix/T1", 10, "closed"))
            invoke(self.args + ["--project-id", "P2"], 2)
            invoke(self.args + ["--task", "../invalid"], 2)
            invoke(self.args + ["--project", self.flow.root], 2)
            run.assert_not_called()

    def test_live_status_checks_grant_before_every_get_and_never_syncs(self):
        policy = Policy(self.project.parent / "store", self.project)
        policy.configure("owner", "v1")
        scope = quality_cli.status_scope(self.row)
        args = self.args + ["--store", policy.vault.parent, "--task", "T1",
                            "--actor", "owner", "--live"]
        with patch("subprocess.run") as run:
            invoke(args, 2)
            run.assert_not_called()
            policy.approve("owner", *scope)
            api = self.flow.api
            def read(command, **kwargs):
                self.assertEqual(command[-2], "GET")
                self.assertIsNone(kwargs["input"])
                path = command[-1].removeprefix("repos/org/demo/")
                if run.call_count == 4:
                    policy.revoke("owner", *scope)
                return subprocess.CompletedProcess(command, 0, json.dumps(api.request("GET", path)))
            run.side_effect = read
            row, = invoke(args)["tasks"]
            self.assertEqual((row["branch_tip"], row["pr_state"]), ("h", "open"))
            invoke(args, 2)
            self.assertEqual(run.call_count, 4)
            self.assertEqual(self.flow._load("T1"), self.row)


class VerificationTests(unittest.TestCase):
    def setUp(self):
        fixture = test_quality_integration.LocalGateTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        root = fixture.repo.parent
        project = root / "project"
        project.mkdir()
        self.policy = Policy(root / "operator", project)
        self.policy.configure("owner", "v1")
        fixture.repo.chmod(0o700)
        fixture.policy = self.policy
        fixture.contract["cases"][0]["data"] = {"path": "settings.json", "key": "capacity"}
        provider = fixture.provider()
        provider._scenario = quality_cli.file_scenario
        pin = quality.seal(self.policy, fixture.contract, fixture.base, fixture.head, provider)
        fixture.revision.update(acceptance=pin["acceptance"])
        refs = {k: "refs/agentc/" + k for k in ("head", "base", "candidate")}
        for k, ref in refs.items():
            fixture.git("update-ref", ref, fixture.revision[k])
        self.fixture = fixture
        self.plan = dict(mirror=str(fixture.repo), refs=refs, checks=fixture.commands,
                         evaluator="operator", revision=fixture.revision, attempt=1,
                         reviews={"combined": fixture.review(fixture.revision, "combined", {})})
        self.path = self.policy.vault / "quality-T1.json"
        self.args = ["quality", "verify", "--project", project,
                     "--store", self.policy.vault.parent, "--task", "T1", "--actor", "owner"]
        self.approve()

    def approve(self):
        self.path.write_text(json.dumps(self.plan))
        self.policy.approve("owner", *quality_cli.verify_scope("T1", self.plan))

    def test_verify_real_commands_on_merge_and_handle_stale_inputs(self):
        self.fixture.value.write_text("private uncommitted text")
        result = invoke(self.args)
        self.assertEqual(result["gates"], dict.fromkeys(quality.CHECKS, "passed"))
        self.assertFalse(result["merge_allowed"])
        self.assertNotIn("capacity", str(result))
        self.fixture.git("update-ref", self.plan["refs"]["head"], self.fixture.base)
        self.assertEqual(invoke(self.args, 1)["status"], "stale")
        self.policy.configure("owner", "v2")
        invoke(self.args, 2)
        self.approve()
        self.assertEqual(invoke(self.args, 1)["status"], "stale")

    def test_reject_modified_plan_or_findings_and_escalate_third_failure(self):
        self.plan.update(attempt=3, reviews={})
        self.path.write_text(json.dumps(self.plan))
        with patch("quality.isolated_check") as check:
            invoke(self.args, 2)
            check.assert_not_called()
        self.approve()
        result = invoke(self.args, 1)
        self.assertEqual(result["status"], "escalate")
        self.assertEqual(result["failed"]["acceptance"], ["combined"])
        self.assertFalse(result["merge_allowed"])

    def test_new_file_and_null_field_need_matching_reference_and_candidate(self):
        f = self.fixture
        f.git("checkout", "-qb", "new-file", f.head)
        (f.repo / "new.txt").write_text("ready")
        f.value.write_text('{"capacity":1,"limit":null,"options":{"agentc.missing":true}}')
        f.git("add", ".")
        f.git("commit", "-qm", "add file and nullable limit")
        reference = f.git("rev-parse", "HEAD")
        f.contract["cases"] = [
            dict(requirement="R", data={"path": "new.txt"}, expected="ready"),
            dict(requirement="R", data={"path": "settings.json", "key": "limit"}, expected=None),
            dict(requirement="R", data={"path": "settings.json", "key": "options"},
                 expected={"agentc.missing": True}),
        ]
        provider = f.provider()
        provider._scenario = quality_cli.file_scenario
        with self.assertRaises(quality.MissingObservation):
            quality.seal(self.policy, f.contract, f.base, f.head, provider)
        pins = self.plan["revision"]
        pins["acceptance"] = quality.seal(
            self.policy, f.contract, f.base, reference, provider)["acceptance"]
        self.approve()
        self.assertIn("hidden", invoke(self.args, 1)["failed"]["acceptance"])
        f.git("checkout", "-qb", "updated", f.base)
        f.git("merge", "--no-ff", "-qm", "candidate", reference)
        pins.update(head=reference, candidate=f.git("rev-parse", "HEAD"))
        for key, ref in self.plan["refs"].items():
            f.git("update-ref", ref, pins[key])
        self.approve()
        self.assertEqual(invoke(self.args)["status"], "passed")

    def test_report_includes_public_references_without_private_review_details(self):
        self.plan["reviews"]["combined"]["findings"] = [
            dict(kind="blocker", requirement="R", evidence="private", reproduce="private"),
            dict(kind="advice", requirement="R"),
        ]
        self.approve()
        result = invoke(self.args, 1)
        self.assertEqual(result["exemptions"], self.fixture.contract["exemptions"])
        for key in ("blockers", "advice"):
            self.assertEqual(result[key], [dict(role="combined", requirement="R")])
        self.assertNotIn("private", str(result))

    def test_factory_skill_update_requires_pinned_alias_mode_and_independent_review(self):
        f = self.fixture
        f.git("checkout", "-qb", "factory", f.base)
        skill = f.repo / "skills/agentc/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("# Interview\n")
        for host in (".agents", ".claude"):
            alias = f.repo / host / "skills/agentc"
            alias.parent.mkdir(parents=True)
            alias.symlink_to("../../skills/agentc")
        f.git("add", ".")
        f.git("commit", "-qm", "factory baseline")
        base = f.git("rev-parse", "HEAD")
        f.git("checkout", "-qb", "docs/T90")
        text = "# Interview\nResume with --request resume\n"
        skill.write_text(text)
        f.git("commit", "-qam", "document resumption")
        head = f.git("rev-parse", "HEAD")
        f.git("checkout", "-q", "factory")
        f.git("merge", "--no-ff", "-qm", "candidate", "docs/T90")
        pins = self.plan["revision"]
        pins.update(base=base, head=head, candidate=f.git("rev-parse", "HEAD"))
        for key, ref in self.plan["refs"].items():
            f.git("update-ref", ref, pins[key])
        f.contract.update(requirements={"R": "Document read-only interview resumption"},
                          cases=[dict(requirement="R", data={"path": "skills/agentc/SKILL.md"},
                                      expected=text)])
        provider = quality_cli.LocalProvider(f.repo, "operator", pins.copy, {},
                                             quality_cli.file_scenario, factory_aliases=True)
        pins["acceptance"] = quality.seal(self.policy, f.contract, base, head, provider)["acceptance"]
        checks = {
            "format": "s.endswith('\\n')",
            "lint": "s.startswith('# Interview')",
            "unit": "s.count('--request resume') == 1",
            "regression": "json.loads(Path('settings.json').read_text())['capacity'] == 0",
            "secrets": "'AGENTC_TEST_SECRET=' not in s",
            "journey": "not Path('.agents').exists() and not Path('.claude').exists()",
            "command": "s.splitlines()[-1].endswith('--request resume')",
        }
        self.plan["checks"] = {
            name: test_quality_integration.check(
                "s = Path('skills/agentc/SKILL.md').read_text()\nassert " + condition)
            for name, condition in checks.items()
        }
        self.approve()
        self.assertFalse(invoke(self.args, 2)["merge_allowed"])
        self.plan["factory_aliases"] = True
        self.path.write_text(json.dumps(self.plan))
        self.assertEqual(invoke(self.args, 2)["status"], "blocked")
        self.approve()
        result = invoke(self.args)
        self.assertEqual(result["gates"], dict.fromkeys(quality.CHECKS, "passed"))
        self.assertFalse(result["merge_allowed"])
        self.plan["reviews"]["combined"]["session"] = f.contract["developer"]
        self.approve()
        self.assertEqual(invoke(self.args, 1)["failed"]["acceptance"], ["combined"])
        f.git("update-ref", self.plan["refs"]["head"], base)
        self.assertEqual(invoke(self.args, 1)["status"], "stale")
