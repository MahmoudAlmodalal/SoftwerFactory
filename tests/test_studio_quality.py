import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import studio_quality as quality


class StudioQuality(unittest.TestCase):
    def test_factory_aliases_can_be_verified_at_exact_revision(self):
        import subprocess

        if not (ROOT / ".git").exists():
            self.skipTest("Requires Git checkout")
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        row = {
            "id": "python-syntax",
            "runner": "local",
            "stage": "pre",
            "required": True,
        }
        report = quality.execute(
            ROOT, self.home, {}, {"checks": [row], "sha": revision}
        )
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["sha"], revision)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.root = self.home / "app"
        self.root.mkdir()

    def request(self, action="discover", **data):
        return quality.request(self.root, self.home, "quality." + action, data)

    def test_discovery_reads_names_without_running_or_exposing_untrusted_code(self):
        (self.root / "package.json").write_text(
            json.dumps({"scripts": {"test": "touch leaked", "lint": "echo PRIVATE"}})
        )
        (self.root / "test_app.py").write_text("open('leaked', 'w').close()")
        (self.home / "outside").mkdir()
        (self.home / "outside/test_hidden.py").touch()
        (self.root / "linked").symlink_to(self.home / "outside")
        report = self.request()
        self.assertEqual(set(report["found"]), {"npm:test", "npm:lint", "python-tests"})
        self.assertEqual(report["found"]["python-tests"], "test_app.py")
        self.assertIn("python-syntax", report["suggestions"])
        self.assertIn("cost", report["suggestions"]["python-syntax"])
        self.assertIn("impact", report["suggestions"]["python-syntax"])
        self.assertNotIn("PRIVATE", str(report))
        self.assertFalse((self.root / "leaked").exists())

    def execute(self, checks, phase="pre", **context):
        return quality.execute(
            self.root, self.home, {"phase": phase}, dict(checks=checks, **context)
        )

    def test_local_results_are_ordered_and_cannot_cover_a_missing_github_check(self):
        (self.root / "app.py").write_text("raise RuntimeError()")
        checks = [
            {
                "id": "python-syntax",
                "stage": "pre",
                "required": True,
                "runner": "local",
            },
            {"id": "CI", "stage": "pre", "required": True, "runner": "github"},
        ]
        result = self.execute(checks)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(
            [r["status"] for r in result["results"]], ["passed", "unavailable"]
        )
        self.assertEqual(self.execute(checks[:1])["status"], "passed")
        (self.root / "app.py").write_text("if :")
        self.assertEqual(self.execute(checks)["status"], "failed")
        with self.assertRaises(ValueError):
            quality.validate([dict(checks[0], command="touch leaked")])

    def test_post_merge_requires_exact_revision_and_never_runs_a_repair(self):
        checks = [{"id": "CI", "stage": "post", "required": True, "runner": "github"}]
        sha = "1" * 40
        github = {"sha": "2" * 40, "github_checks": {"CI": "passed"}}
        result = self.execute(checks, "post", sha=sha, github=github)
        self.assertEqual(result["status"], "unavailable")
        github["sha"] = sha
        result = self.execute(checks, "post", sha=sha, github=github)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["sha"], sha)
        github["github_checks"]["CI"] = "failed"
        result = self.execute(checks, "post", sha=sha, github=github)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["approval_required"])
        self.assertEqual(result["recommendation"], "repair-or-revert")
        self.assertFalse(list(self.root.iterdir()))

    def approve_once(self, proposal):
        import studio_permissions

        studio_permissions.request(
            self.root,
            self.home,
            "permission.approve",
            {"id": proposal["permission"]["id"], "duration": "once"},
        )

    def test_prepare_ci_needs_matching_consent_and_passing_isolated_trial(self):
        import yaml

        manifest = self.root / "package.json"
        manifest.write_text("{}")
        check = {
            "id": "json-syntax",
            "stage": "pre",
            "required": True,
            "runner": "github",
        }
        pending = self.request("prepare", check=check)
        self.assertEqual(pending["status"], "pending")
        self.assertFalse((self.root / ".github").exists())
        self.approve_once(pending)
        manifest.write_text("{")
        changed = self.request("prepare", check=check)
        self.assertEqual(changed["status"], "pending")
        self.approve_once(changed)
        self.assertEqual(self.request("prepare", check=check)["status"], "failed")
        self.assertFalse((self.root / ".github").exists())
        manifest.write_text("{}")
        result = self.request("prepare", check=check)
        self.assertEqual(result["status"], "prepared")
        path = self.root / result["path"]
        self.assertEqual(path.parent, self.root / ".github/workflows")
        ci = yaml.safe_load(path.read_text())
        self.assertIn("pull_request", ci["on"])
        self.assertEqual(ci["permissions"], {"contents": "read"})
        self.assertIn("json.loads", ci["jobs"]["check"]["steps"][1]["run"])
        path.write_text("existing")
        with self.assertRaises(ValueError):
            self.request("prepare", check=check)
        self.assertEqual(path.read_text(), "existing")

    def test_manual_run_ignores_supplied_evidence_and_uses_only_fixed_commands(self):
        (self.root / "package.json").write_text('{"scripts":{"test":"touch bad"}}')
        checks = [
            {"id": "npm:test", "stage": "pre", "required": False, "runner": "local"},
            {"id": "CI", "stage": "pre", "required": True, "runner": "github"},
            {"id": "json-syntax", "stage": "pre", "required": True, "runner": "local"},
        ]
        data = {
            "checks": checks,
            "sha": "1" * 40,
            "github": {"sha": "1" * 40, "github_checks": {"CI": "passed"}},
        }
        self.approve_once(self.request("run", **data))
        result = self.request("run", **data)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(
            [r["status"] for r in result["results"]],
            ["unavailable", "unavailable", "passed"],
        )
        self.assertFalse((self.root / "bad").exists())

    def test_prepared_local_tool_is_visible_without_trusting_project_copies(self):
        (self.root / "app.py").write_text("x = 1")
        check = {
            "id": "python-syntax",
            "stage": "pre",
            "required": True,
            "runner": "local",
        }
        self.approve_once(self.request("prepare", check=check))
        result = self.request("prepare", check=check)
        self.assertEqual(result["status"], "prepared")
        path = self.root / result["path"]
        self.assertEqual(path.parent, self.root / ".agentc/checks")
        self.assertEqual(self.request()["found"]["python-syntax"], result["path"])
        path.write_text("raise SystemExit(0)")
        (self.root / "app.py").write_text("if :")
        self.assertEqual(self.execute([check])["status"], "failed")

    def test_linked_workflow_destination_is_rejected(self):
        outside = self.home / "outside"
        outside.mkdir()
        (self.root / ".github").symlink_to(outside)
        (self.root / "app.py").write_text("pass")
        check = {
            "id": "python-syntax",
            "stage": "pre",
            "required": True,
            "runner": "github",
        }
        with self.assertRaises(ValueError):
            self.request("prepare", check=check)
        self.assertEqual(list(outside.iterdir()), [])

    def test_discovers_workflow_jobs_without_reading_step_commands_into_the_report(
        self,
    ):
        folder = self.root / ".github/workflows"
        folder.mkdir(parents=True)
        (folder / "ci.yaml").write_text(
            "jobs:\n  unit:\n    name: Python tests\n    steps:\n      - run: echo PRIVATE\n  lint:\n    runs-on: ubuntu-latest\n"
        )
        inventory = self.request()
        self.assertEqual(inventory["jobs"], ["Python tests", "lint"])
        self.assertNotIn("PRIVATE", str(inventory))
