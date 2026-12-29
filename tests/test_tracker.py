import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import tracker


class Remote:
    repo = "org/demo"
    project = "P1"

    def __init__(self):
        self.issues = []
        self.items = {}
        self.interrupt = set()
        self.pulls = []
        self.protection = {}
        self.publisher = 17
        self.reviews = []
        self.merges = []
        self.parents = {}
        self.refs = {"main": "m", "staging": "s"}
        self.commits = [{"commit": {"message": "feat: export #7"}}]

    def request(self, method, path, data=None):
        if path.startswith("git/ref/heads/"):
            return {"object": {"sha": self.refs[path[14:]]}}
        if path == "git/refs":
            self.refs[data["ref"][11:]] = data["sha"]
            return data
        if path.startswith("git/matching-refs/"):
            return [
                {"ref": "refs/heads/" + b, "object": {"sha": sha}}
                for b, sha in self.refs.items()
                if path.endswith("/" + b)
            ]
        if path == "pulls?state=all":
            return self.pulls
        if path.startswith("branches/"):
            if method == "PUT":
                self.protection[path] = dict(
                    data,
                    enforce_admins={"enabled": True},
                    allow_force_pushes={"enabled": False},
                    allow_deletions={"enabled": False},
                )
            return self.protection.get(path, {})
        if path.startswith("git/commits/"):
            return {
                "parents": [
                    {"sha": x}
                    for x in self.parents.get(path.split("/")[-1], ["s", "h"])
                ],
                "tree": {"sha": "tree"},
            }
        if path.endswith("/check-runs"):
            return {
                "check_runs": [
                    {
                        "name": "qa",
                        "app": {"id": self.publisher},
                        "conclusion": "success",
                        "status": "completed",
                    }
                ]
            }
        if path.startswith("pulls/"):
            pr = self.pulls[int(path.split("/")[1]) - 10]
            if path.endswith("/reviews"):
                return self.reviews
            if path.endswith("/merge"):
                self.merges.append(data)
                sha = "merged" + str(len(self.merges))
                self.refs[pr["base"]["ref"]] = sha
                self.parents[sha] = [pr["base"]["sha"]]
                if data["merge_method"] == "merge":
                    self.parents[sha].append(data["sha"])
                pr.update(merged=True, state="closed", merge_commit_sha=sha)
                return self.reply("merge", {"merged": True, "sha": sha})
            return pr
        if method == "DELETE":
            del self.refs[path[15:]]
            return self.reply("cleanup", None)
        if path.startswith("compare/"):
            return {
                "commits": self.commits,
                "ahead_by": len(self.commits),
                "behind_by": 0,
            }
        if path == "pulls":
            pr = dict(
                data,
                number=len(self.pulls) + 10,
                state="open",
                merged=False,
                mergeable=True,
                merge_commit_sha="test",
                draft=False,
            )
            for field in ("head", "base"):
                ref = data[field]
                pr[field] = {
                    "ref": ref,
                    "sha": self.refs[ref],
                    "repo": {"full_name": self.repo},
                }
            self.pulls.append(pr)
            return self.reply("pr", pr)
        if path == "issues?state=all":
            return self.issues
        if path == "issues":
            issue = dict(data, number=7, node_id="I7", state="open", updated_at="a")
            self.issues.append(issue)
            return self.reply("issue", issue)
        if path == "issues/7":
            if method == "PATCH":
                self.issues[0].update(data)
            return self.issues[0]
        raise AssertionError(path)

    def reply(self, operation, value):
        if operation in self.interrupt:
            self.interrupt.remove(operation)
            raise TimeoutError
        return value

    def attach(self, node):
        return self.reply("project", self.items.setdefault(node, "item-1"))


class TrackerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.remote = Remote()
        self.workflow = tracker.Tracker(
            self.root / "state", self.remote, checks={"qa": 17}, owners={"owner"}
        )

    def prepare(self, kind="fix", sensitive=False):
        self.workflow.sync("F-1", "Add export")
        branch = self.workflow.start("F-1", kind, sensitive=sensitive)["branch"]
        self.remote.refs[branch] = "h"
        self.open_pr(kind)
        return self.workflow.candidate("F-1")

    def test_import_existing_issue_with_legacy_marker(self):
        self.remote.request("POST", "issues", {"title": "task", "body": "text\n<!-- AgentC T44 -->"})
        self.assertEqual(self.workflow.adopt("T44", 7)["item"], "item-1")
        with self.assertRaises(tracker.Blocked):
            self.workflow.adopt("T45", 7)
        self.assertEqual(len(self.remote.issues), 1)

    def test_manual_pr_lost_link_or_closed_issue_prevents_merge(self):
        candidate = self.prepare()
        self.workflow.protect()
        with self.assertRaises(tracker.Blocked):
            self.workflow.start("F-1", "fix", sensitive=True)
        pr = self.remote.pulls[0]
        original = pr["body"]
        pr["body"] = original.replace("Refs #7", "Refs #8")
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", candidate)
        pr["body"] = original
        self.remote.issues[0]["state"] = "closed"
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", candidate)
        self.assertFalse(self.remote.merges)

    def test_sync_and_finish_revalidate_issue_and_receipt(self):
        candidate = self.prepare()
        self.workflow.protect()
        self.workflow.merge("F-1", candidate)
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", dict(candidate, head="different"))
        self.remote.issues[0]["body"] = "reassigned"
        with self.assertRaises(tracker.Blocked):
            self.workflow.finish("F-1")
        with self.assertRaises(tracker.Blocked):
            self.workflow.sync("F-1", "title")
        self.assertEqual(self.remote.issues[0]["state"], "open")
        self.remote.issues[0].update(body="<!-- agentc:F-1 -->", state="closed")
        with patch.object(self.remote, "request", wraps=self.remote.request) as request:
            self.workflow.finish("F-1")
            request.assert_called_once_with("GET", "issues/7")

    def test_current_verified_gates_only(self):
        candidate = self.prepare()
        self.workflow.checks = dict.fromkeys(tracker.GATES, 17)
        self.workflow.protect()
        request = self.remote.request
        checks = []

        def publisher(method, path, data=None):
            if path == "check-runs":
                checks.append(dict(data, app={"id": 17}))
                return checks[-1]
            if path.endswith("/check-runs"):
                return {"check_runs": checks}
            return request(method, path, data)

        self.remote.request = publisher
        report = dict(mode="fixture", revision=dict(candidate, policy="p", acceptance="a"),
                      gates=dict.fromkeys(tracker.GATES, "passed"))
        with self.assertRaises(tracker.Blocked):
            self.workflow.publish("F-1", report, "p", "a")
        report["mode"] = "verified"
        for _ in range(2):
            self.workflow.publish("F-1", report, "p", "a")
        self.assertEqual(len(checks), 5)
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", candidate, policy="p2", acceptance="a")
        self.workflow.merge("F-1", candidate, policy="p", acceptance="a")

    def test_squash_requires_protection_trusted_current_candidate_and_verification(
        self,
    ):
        version = self.prepare()
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", version)
        self.workflow.protect()
        self.remote.publisher = 999
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", version)
        self.remote.publisher = 17
        self.remote.refs["staging"] = "new"
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", version)
        self.assertEqual(self.remote.merges, [])
        self.remote.refs["staging"] = "s"
        self.remote.interrupt.add("merge")
        with self.assertRaises(TimeoutError):
            self.workflow.merge("F-1", version)
        self.assertIn("fix/F-1", self.remote.refs)
        self.remote.interrupt.add("cleanup")
        with self.assertRaises(TimeoutError):
            self.workflow.merge("F-1", version)
        self.workflow.merge("F-1", version)
        self.assertEqual(self.remote.merges, [{"sha": "h", "merge_method": "squash"}])
        self.assertNotIn("fix/F-1", self.remote.refs)

    def test_sensitive_pr_requires_owner_review_at_head(self):
        version = self.prepare("feat", True)
        self.workflow.protect()
        self.remote.reviews = [
            {
                "user": {"login": "owner", "type": "User"},
                "state": "APPROVED",
                "commit_id": "old",
            }
        ]
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", version)
        self.remote.reviews[0].update(commit_id="h")
        self.assertEqual(self.workflow.merge("F-1", version)["merged"], "merged1")

    def test_hotfix_waits_for_backmerge_and_staging_checks(self):
        self.remote.parents["test"] = ["m", "h"]
        version = self.prepare("hotfix")
        self.assertEqual(version["base"], "m")
        self.workflow.protect()
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", version)
        self.remote.reviews = [
            {
                "user": {"login": "owner", "type": "User"},
                "state": "APPROVED",
                "commit_id": "h",
            }
        ]
        self.workflow.merge("F-1", version)
        self.open_pr("backmerge")
        self.remote.pulls[-1]["mergeable"] = False
        with self.assertRaises(tracker.Blocked):
            self.workflow.candidate("F-1")
        with self.assertRaises(tracker.Blocked):
            self.workflow.finish("F-1")
        self.remote.pulls[-1]["mergeable"] = True
        self.remote.parents["test"] = ["s", "merged1"]
        self.workflow.merge("F-1", self.workflow.candidate("F-1"))
        self.assertEqual(
            [x["merge_method"] for x in self.remote.merges], ["merge", "merge"]
        )
        self.remote.publisher = 999
        with self.assertRaises(tracker.Blocked):
            self.workflow.finish("F-1")
        self.assertEqual(self.remote.issues[0]["state"], "open")
        self.remote.publisher = 17
        self.assertEqual(self.workflow.finish("F-1")["state"], "closed")
        self.assertEqual(self.remote.refs, {"main": "merged1", "staging": "merged2"})

    def test_release_preserves_both_branches_and_requires_protected_history(self):
        self.workflow.sync("F-1", "Release")
        self.open_pr("release")
        self.remote.parents["test"] = ["m", "s"]
        version = self.workflow.candidate("F-1")
        self.remote.reviews = [
            {
                "user": {"login": "owner", "type": "User"},
                "state": "APPROVED",
                "commit_id": "s",
            }
        ]
        self.workflow.protect()
        rules = self.remote.protection["branches/staging/protection"]
        rules["allow_force_pushes"] = {"enabled": True}
        with self.assertRaises(tracker.Blocked):
            self.workflow.merge("F-1", version)
        rules["allow_force_pushes"] = {"enabled": False}
        result = self.workflow.merge("F-1", version)
        self.assertEqual(self.remote.parents[result["merged"]], ["m", "s"])
        self.assertEqual(self.remote.refs["staging"], "s")
        self.assertEqual(self.remote.merges[0]["merge_method"], "merge")

    @patch("subprocess.run")
    def test_live_adapter_requires_scope_and_excludes_source_repository(self, run):
        with self.assertRaises(PermissionError):
            tracker.GitHub("MahmoudAlmodalal/SoftwerFactory", "P1", disposable=True)
        api = tracker.GitHub("org/demo", "P1")
        with self.assertRaises(PermissionError):
            api.request("POST", "issues", {"title": "title"})
        scoped = tracker.GitHub("org/demo", "P1", authorize=lambda *args: True)
        with self.assertRaises(PermissionError):
            tracker.Tracker(self.root, scoped, checks={"qa": 17}).protect()
        with self.assertRaises(PermissionError):
            scoped.request("DELETE", "git/refs/heads/main")
        run.assert_not_called()
        run.return_value.stdout = json.dumps(
            {"data": {"addProjectV2ItemById": {"item": {"id": "PVTI"}}}}
        )
        self.assertEqual(scoped.attach("I7"), "PVTI")
        self.assertEqual(
            json.loads(run.call_args.kwargs["input"])["variables"],
            {"project": "P1", "content": "I7"},
        )
        run.return_value.stdout = "[]"
        self.assertEqual(scoped.request("GET", "pulls?state=all"), [])
        self.assertIn(
            "repos/org/demo/pulls?state=all&per_page=100&page=1", run.call_args.args[0]
        )

    def open_pr(self, kind="feat"):
        return self.workflow.pull(
            "F-1",
            kind,
            scope="Export",
            evidence="unit tests",
            risks="latency",
            missing="load tests",
        )

    def test_branch_commit_gate_and_lost_pr_response(self):
        self.workflow.sync("F-1", "Add export")
        branch = self.workflow.start("F-1", "feat")["branch"]
        self.assertEqual(self.remote.refs[branch], "s")
        self.remote.refs[branch] = "h"
        self.remote.commits[0]["commit"]["message"] = "missing reference"
        with self.assertRaises(tracker.Blocked):
            self.open_pr()
        self.remote.commits[0]["commit"]["message"] = "feat(csv): export #7"
        self.remote.interrupt.add("pr")
        with self.assertRaises(TimeoutError):
            self.open_pr()
        self.assertEqual(self.open_pr()["pr"], 10)
        self.assertEqual(len(self.remote.pulls), 1)
        for field in ("#7", "Export", "unit tests", "latency", "load tests"):
            self.assertIn(field, self.remote.pulls[0]["body"])

    def test_replay_lost_issue_and_project_responses(self):
        self.remote.interrupt.update({"issue", "project"})
        for _ in range(2):
            with self.assertRaises(TimeoutError):
                self.workflow.sync("F-1", "Add export")
        result = tracker.Tracker(self.root / "state", self.remote).sync(
            "F-1", "Add export"
        )
        self.assertEqual((result["issue"], result["item"]), (7, "item-1"))
        self.assertEqual(len(self.remote.issues), 1)
        self.assertEqual(self.remote.items, {"I7": "item-1"})

    def test_offline_conflict_retains_edit_after_agreed_remote_resolution(self):
        self.workflow.sync("F-1", "Add export")
        self.workflow.offline("F-1", "closed")
        self.remote.issues[0].update(updated_at="b")
        conflict = self.workflow.sync("F-1", "Add export")
        self.assertEqual(
            conflict["conflict"], {"remote": "open", "local": "closed", "updated": "b"}
        )
        with self.assertRaises(tracker.Blocked):
            self.workflow.sync("F-1", "Add export", accept_remote="a")
        result = self.workflow.sync("F-1", "Add export", accept_remote="b")
        self.assertEqual(result["state"], "open")
        self.assertEqual(result["history"][0]["local"], "closed")
        self.workflow.offline("F-1", "closed")
        self.assertEqual(self.workflow.sync("F-1", "Add export")["state"], "closed")
