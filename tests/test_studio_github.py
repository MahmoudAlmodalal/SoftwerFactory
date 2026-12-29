"""Operator-side GitHub workflow against disposable local and API fixtures."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import studio_github as gh
import studio_permissions


class Transport(unittest.TestCase):
    @patch("subprocess.run")
    def test_fixed_host_repo_and_redacted_failure(self, command):
        with self.assertRaises(ValueError):
            gh.GitHub("org/../repo")
        client = gh.GitHub("demo/sample")
        command.return_value = subprocess.CompletedProcess([], 0, '{"number": 42}')
        self.assertEqual(client.api("issues", "POST", {"title": "Fix"})["number"], 42)
        args = command.call_args.args[0]
        self.assertIn("github.com", args)
        self.assertIn("repos/demo/sample/issues", args)
        self.assertEqual(
            json.loads(command.call_args.kwargs["input"]), {"title": "Fix"}
        )
        with self.assertRaises(ValueError):
            client.api("../private")
        command.return_value = subprocess.CompletedProcess([], 1, "", "SECRET")
        with self.assertRaises(ValueError) as error:
            client.graphql("query {viewer {id}}", {})
        self.assertNotIn("SECRET", str(error.exception))

    def test_push_isolated_from_checkout_and_cannot_replace_existing_branch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Demo",
                    "-c",
                    "user.email=a@example.test",
                    "commit",
                    "--allow-empty",
                    "-qm",
                    "test",
                ],
                cwd=root,
                check=True,
            )
            head = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=root, text=True
            ).strip()
            run = subprocess.run

            def offline(args, **kwargs):
                if "push" in args:
                    self.assertIn("--force-with-lease=refs/heads/fix:", args)
                    self.assertIn(head + ":refs/heads/fix", args)
                    self.assertIn("https://github.com/demo/sample.git", args)
                    self.assertNotEqual(kwargs["cwd"], root)
                    return subprocess.CompletedProcess(args, 0, "")
                return run(args, **kwargs)

            with patch("subprocess.run", side_effect=offline) as command:
                client = gh.GitHub("demo/sample")
                with self.assertRaises(ValueError):
                    client.push(root, "fix", "b" * 40)
                client.push(root, "fix", head)
                self.assertEqual(
                    sum("push" in c.args[0] for c in command.call_args_list), 1
                )


class Remote:
    repo = "demo/sample"

    def __init__(self):
        self.calls = []
        self.responses = {
            "": {
                "full_name": self.repo,
                "default_branch": "trunk",
                "allow_merge_commit": True,
                "allow_squash_merge": True,
            },
            "branches?per_page=100": [
                {"name": "trunk", "protected": True},
                {"name": "dev", "protected": True},
            ],
            "branches/trunk/protection": {},
            "branches/dev/protection": {},
            "rules/branches/trunk": [{"type": "pull_request"}],
            "rules/branches/dev": [],
        }

    def api(self, path, method="GET", payload=None):
        self.calls.append((path, method, payload))
        return self.responses[path]


class StudioGitHub(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "demo"
        self.root.mkdir()
        self.settings = {
            "repo": "demo/sample",
            "primary": "trunk",
            "staging": "dev",
            "enabled": True,
        }
        self.remote = Remote()
        self.data = {
            "settings": self.settings,
            "operation": "discover",
            "saved": {"studio": {"github": self.settings}},
        }

    def call(self, action):
        return gh.request(
            self.root, self.home, "github." + action, self.data, github=self.remote
        )

    def test_review_is_offline_and_bound_to_enabled_project(self):
        self.settings["enabled"] = False
        with self.assertRaises(ValueError):
            self.call("prepare")
        self.settings["enabled"] = True
        self.data["digest"] = self.call("prepare")["digest"]
        self.settings["repo"] = "demo/other"
        with self.assertRaises(ValueError):
            self.call("execute")
        self.assertFalse(self.remote.calls)

    def approved(self):
        self.data["digest"] = self.call("prepare")["digest"]
        decision = self.call("execute")["permission"]
        self.assertEqual(decision["reason"], "pending")
        studio_permissions.request(
            self.root,
            self.home,
            "permission.approve",
            {"id": decision["id"], "duration": "once"},
        )
        return self.call("execute")["result"]

    def test_discovery_proposes_strategy_without_modifying_remote(self):
        info = self.approved()
        self.assertEqual(info["proposal"]["strategy"], "staging")
        self.assertEqual(info["proposal"]["primary"], "trunk")
        self.assertEqual(info["branches"][0]["rules"], ["pull_request"])
        self.assertTrue(all(c[1] == "GET" for c in self.remote.calls))
        self.assertEqual(self.call("execute")["permission"]["reason"], "pending")

    def test_push_new_task_ref_only_and_pr_uses_matching_remote_commit(self):
        head = "a" * 40
        self.data.update(operation="push", branch="trunk", head=head)
        with self.assertRaises(ValueError):
            self.call("prepare")
        self.data.update(branch="fix/scope")
        self.remote.push = lambda root, branch, sha: self.assertEqual(
            (root, branch, sha), (self.root, "fix/scope", head)
        )
        self.remote.responses["branches/fix%2Fscope"] = {"commit": {"sha": head}}
        self.assertEqual(self.approved()["sha"], head)
        self.data.update(
            operation="pr", release=False, title="fix: scoped", body="Reviewed"
        )
        self.remote.responses["pulls"] = {"number": 22, "head": {"sha": head}}
        self.assertEqual(self.approved()["number"], 22)
        self.assertEqual(
            self.remote.calls[-1],
            (
                "pulls",
                "POST",
                {
                    "head": "fix/scope",
                    "base": "trunk",
                    "title": "fix: scoped",
                    "body": "Reviewed",
                },
            ),
        )
        self.remote.responses["branches/fix%2Fscope"]["commit"]["sha"] = "b" * 40
        with self.assertRaises(ValueError):
            self.approved()
        self.assertEqual([m for _, m, _ in self.remote.calls].count("POST"), 1)

    def merge_fixture(self):
        head, base, candidate, merged = (x * 40 for x in "abcd")
        self.settings.update(
            strategy="staging", checks={"ci": 31}, owners=["owner"], method="squash"
        )
        self.data.update(
            operation="merge",
            branch="feat",
            head=head,
            number=7,
            candidate=candidate,
            base_sha=base,
        )
        self.pr = {
            "state": "open",
            "draft": False,
            "merged": False,
            "mergeable": True,
            "merge_commit_sha": candidate,
            "user": {"login": "dev"},
            "head": {"sha": head, "ref": "feat", "repo": {"full_name": "demo/sample"}},
            "base": {"sha": base, "ref": "dev"},
        }
        protected = {
            "required_status_checks": {
                "strict": True,
                "checks": [{"context": "ci", "app_id": 31}],
            },
            "required_pull_request_reviews": {
                "dismiss_stale_reviews": True,
                "required_approving_review_count": 1,
            },
            "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "enforce_admins": {"enabled": True},
        }
        self.check = {
            "name": "ci",
            "app": {"id": 31},
            "status": "completed",
            "conclusion": "success",
        }
        self.remote.responses.update(
            {
                "branches/dev/protection": protected,
                "branches/trunk/protection": protected,
                "branches/dev": {"commit": {"sha": base}},
                "branches/feat": {"commit": {"sha": head}},
                "pulls/7": self.pr,
                "pulls/7/reviews?per_page=100": [
                    {
                        "user": {"type": "User", "login": "owner"},
                        "state": "APPROVED",
                        "commit_id": head,
                    }
                ],
                "git/commits/" + candidate: {
                    "tree": {"sha": "e" * 40},
                    "parents": [{"sha": base}, {"sha": head}],
                },
                "git/commits/" + merged: {
                    "tree": {"sha": "e" * 40},
                    "parents": [{"sha": base}],
                },
                f"commits/{candidate}/check-runs?per_page=100": {
                    "check_runs": [self.check]
                },
                f"commits/{merged}/check-runs?per_page=100": {
                    "check_runs": [dict(self.check, conclusion="failure")]
                },
            }
        )

    def test_merge_requires_trusted_success_current_review_and_unchanged_candidate(
        self,
    ):
        self.merge_fixture()
        for field, value in [("app", {"id": 1}), ("conclusion", "failure")]:
            old = self.check[field]
            self.check[field] = value
            with self.assertRaises(ValueError):
                self.approved()
            self.check[field] = old
        self.pr["merge_commit_sha"] = "f" * 40
        with self.assertRaises(ValueError):
            self.approved()
        self.pr["merge_commit_sha"] = "c" * 40
        self.settings.update(owners=["other"])
        with self.assertRaises(ValueError):
            self.approved()
        self.assertFalse(any(m == "PUT" for _, m, _ in self.remote.calls))

    def test_postmerge_failure_on_real_commit_stays_open_until_reverified(self):
        self.merge_fixture()
        old = self.remote.api

        def merge(path, method="GET", payload=None):
            if method == "PUT":
                self.assertEqual(path, "pulls/7/merge")
                self.assertEqual(payload, {"merge_method": "squash", "sha": "a" * 40})
                self.pr.update(merged=True, merge_commit_sha="d" * 40)
                self.remote.responses["branches/dev"]["commit"]["sha"] = "d" * 40
                return {"merged": True, "sha": "d" * 40}
            self.assertEqual(method, "GET")
            return old(path, method, payload)

        self.remote.api = merge
        result = self.approved()
        self.assertEqual(result["sha"], "d" * 40)
        self.assertEqual(result["github_checks"], {"ci": "failed"})
        self.assertEqual(result["status"], "open")
        self.assertIn("revert", result["proposals"])
        self.data.update(operation="verify")
        self.remote.responses["commits/" + "d" * 40 + "/check-runs?per_page=100"][
            "check_runs"
        ] = [self.check]
        self.assertEqual(self.approved()["status"], "passed")

    def test_workflow_denial_and_pending_block_transport(self):
        ctx = {
            "studio": {"github": self.settings},
            "revision": "rev",
            "run": "r",
            "agent": {"github": "deny"},
        }
        node = {"github": {"operation": "discover"}}
        with patch("subprocess.run") as command:
            self.assertEqual(
                gh.execute(self.root, self.home, node, ctx)["status"], "failure"
            )
            ctx["agent"] = {}
            result = gh.execute(self.root, self.home, node, ctx)
            self.assertEqual(result["status"], "pending")
            self.assertIn("id", result["permission"])
            command.assert_not_called()

    def test_inspection_supplies_candidate_for_separate_review(self):
        self.merge_fixture()
        self.data = {
            "settings": self.settings,
            "saved": self.data["saved"],
            "operation": "inspect",
            "number": 7,
        }
        result = self.approved()
        self.assertEqual(result["candidate"], "c" * 40)
        self.assertEqual(result["base_sha"], "b" * 40)
        self.assertEqual(result["head"], "a" * 40)
        self.assertTrue(all(method == "GET" for _, method, _ in self.remote.calls))

    def test_required_project_check_needs_trusted_issuer_before_merge(self):
        self.merge_fixture()
        self.data["saved"]["studio"]["checks"] = [
            {"stage": "pre", "id": "lint", "required": True, "runner": "github"}
        ]
        with self.assertRaisesRegex(ValueError, "lint"):
            self.call("prepare")
        self.settings["checks"]["lint"] = 88
        self.settings["checks"]["smoke"] = 77
        self.data["saved"]["studio"]["checks"].append(
            {"stage": "post", "id": "smoke", "required": True, "runner": "github"}
        )
        plan = self.call("prepare")["plan"]
        self.assertEqual(plan["checks"], {"ci": 31, "lint": 88})
        self.assertEqual(plan["post_checks"], {"ci": 31, "smoke": 77})

    def test_same_named_github_check_cannot_replace_required_local_check(self):
        self.merge_fixture()
        self.data["saved"]["studio"]["checks"] = [
            {"stage": "pre", "id": "ci", "required": True, "runner": "local"}
        ]
        with self.assertRaisesRegex(ValueError, "Local candidate"):
            self.approved()
        self.assertFalse(any(m == "PUT" for _, m, _ in self.remote.calls))

    def test_staging_task_preserves_squash_policy(self):
        self.merge_fixture()
        self.settings["method"] = "merge"
        with self.assertRaisesRegex(ValueError, "squash"):
            self.call("prepare")

    def test_verified_remote_commit_can_be_checked_in_an_isolated_mirror(self):
        self.merge_fixture()
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)

            def git(*args):
                return subprocess.check_output(
                    ["git", *args], cwd=project, text=True
                ).strip()

            git("init", "-q")
            (project / "feature.py").write_text("n = 1")
            git("add", "feature.py")
            git(
                "-c",
                "user.name=Demo",
                "-c",
                "user.email=a@example.test",
                "commit",
                "-qm",
                "feature",
            )
            sha = git("rev-parse", "HEAD")
            self.data.update(operation="verify")
            self.data["saved"]["studio"]["checks"] = [
                {
                    "stage": "post",
                    "id": "python-syntax",
                    "runner": "local",
                    "required": True,
                }
            ]
            self.pr.update(merged=True, merge_commit_sha=sha)
            remote = self.remote.responses
            remote["git/commits/" + sha] = remote["git/commits/" + "d" * 40]
            remote["branches/dev"]["commit"]["sha"] = sha
            remote[f"commits/{sha}/check-runs?per_page=100"] = {
                "check_runs": [self.check]
            }
            real_run = subprocess.run

            def offline(args, **kw):
                if "fetch" in args:
                    self.assertIn("https://github.com/demo/sample.git", args)
                    self.assertEqual(args[-1], sha)
                    args = ["git", "fetch", "--depth=1", str(project), sha]
                    kw["env"] = {"PATH": "/usr/bin:/bin"}
                return real_run(args, **kw)

            self.remote.fetch = gh.GitHub("demo/sample").fetch
            with patch("subprocess.run", side_effect=offline):
                result = self.approved()
            self.assertEqual(result["local_checks"], {"python-syntax": "passed"})
            self.assertEqual(result["status"], "passed")
            self.assertFalse((self.root / ".git").exists())

    def test_tracker_owned_pr_cannot_skip_separate_ledger_review(self):
        self.merge_fixture()
        self.pr["body"] = "<!-- agentc:T12:feat -->\nRefs #12"
        with self.assertRaisesRegex(ValueError, "tracker"):
            self.approved()
        self.assertFalse(any(m == "PUT" for _, m, _ in self.remote.calls))

    def test_release_requires_staging_protection_and_preserves_both_parents(self):
        self.merge_fixture()
        self.data.update(branch="dev", release=True)
        self.pr["head"]["ref"] = "dev"
        self.pr["base"]["ref"] = "trunk"
        responses = self.remote.responses
        responses["branches/trunk"] = responses["branches/dev"]
        responses["branches/dev"] = responses["branches/feat"]
        responses["branches/dev/protection"] = {}
        with self.assertRaisesRegex(ValueError, "protection"):
            self.approved()
        responses["branches/dev/protection"] = responses["branches/trunk/protection"]
        self.assertEqual(self.call("prepare")["plan"]["method"], "merge")
        self.data["operation"] = "verify"
        self.pr.update(merged=True, merge_commit_sha="d" * 40)
        responses["branches/trunk"] = {"commit": {"sha": "d" * 40}}
        with self.assertRaisesRegex(ValueError, "ancestry"):
            self.approved()
        responses["git/commits/" + "d" * 40]["parents"].append({"sha": "a" * 40})
        self.assertEqual(self.approved()["sha"], "d" * 40)

    def test_workspace_binds_saved_project_and_requires_approval_even_under_auto(self):
        from studio_api import Workspace

        w = Workspace(self.root, self.home)
        doc = {
            "mode": "feature",
            "name": "Demo",
            "goal": "Test operation",
            "diagrams": "none",
            "studio": {"github": self.settings, "permissions": {"github": "auto"}},
        }
        with patch("subprocess.run") as command:
            self.data["digest"] = w.request("github.prepare", self.data)["digest"]
            with self.assertRaisesRegex(ValueError, "Save and review"):
                w.request("github.execute", self.data)
            w.request("save", {"doc": doc, "etag": w.state()["etag"]})
            permission = w.request("github.execute", self.data)["permission"]
            self.assertEqual(permission["reason"], "pending")
            self.assertEqual(permission["mode"], "each")
            command.assert_not_called()

    def test_failed_candidate_reports_failure_without_attempting_merge(self):
        self.merge_fixture()
        self.check["conclusion"] = "failure"
        node = {"github": self.data}
        ctx = {
            "run": "fixture",
            "revision": "revision",
            "studio": self.data["saved"]["studio"],
        }
        with patch.object(gh, "GitHub", return_value=self.remote):
            decision = gh.execute(self.root, self.home, node, ctx)["permission"]
            studio_permissions.request(
                self.root,
                self.home,
                "permission.approve",
                {"id": decision["id"], "duration": "once"},
            )
            outcome = gh.execute(self.root, self.home, node, ctx)
        self.assertEqual(outcome["status"], "failure")
        self.assertIn("ci", outcome["output"])
        self.assertTrue(all(m == "GET" for _, m, _ in self.remote.calls))

    def test_lost_merge_receipt_requires_reconciliation(self):
        self.merge_fixture()

        def transport(path, method="GET", payload=None):
            if method == "PUT":
                raise ValueError("Lost response")
            return self.remote.responses[path]

        self.remote.api = transport
        ctx = {
            "run": "fixture",
            "revision": "revision",
            "studio": self.data["saved"]["studio"],
        }
        node = {"github": self.data}
        with patch.object(gh, "GitHub", return_value=self.remote):
            decision = gh.execute(self.root, self.home, node, ctx)["permission"]
            studio_permissions.request(
                self.root,
                self.home,
                "permission.approve",
                {"id": decision["id"], "duration": "once"},
            )
            outcome = gh.execute(self.root, self.home, node, ctx)
        self.assertEqual(outcome["status"], "unknown")
        self.assertIn("Inspect remote state", outcome["output"])
