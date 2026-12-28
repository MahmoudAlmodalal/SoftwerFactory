"""Exercise scoped submissions with real Git objects in disposable local repositories."""

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_tracker import Remote, tracker


class CandidateRemote(Remote):
    def __init__(self, project):
        super().__init__()
        self.temp = tempfile.TemporaryDirectory()
        self.gitdir = Path(self.temp.name)
        self.git("clone", "--bare", "--no-local", str(project), ".")
        self.refs = dict.fromkeys(("main", "staging"), self.git("rev-parse", "HEAD"))
        self.checks = {}
        self.submissions = []

    def close(self):
        self.temp.cleanup()

    def git(self, *args, data=None):
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Test",
             "-c", "user.email=demo@example.test", *args],
            cwd=self.gitdir, input=data, stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_ALLOW_PROTOCOL": "file"},
        ).decode().strip()

    def create_commit(self, branch, expected_head, message, additions):
        if self.refs[branch] != expected_head:
            raise tracker.Blocked("Branch moved")
        self.git("read-tree", expected_head)
        for path, data in additions.items():
            oid = self.git("hash-object", "-w", "--stdin", data=data)
            self.git("update-index", "--add", "--cacheinfo", "100644", oid, path)
        head = self.git("commit-tree", self.git("write-tree"), "-p", expected_head,
                        "-m", message)
        self.submissions.append(head)
        self.refs[branch] = head
        self.commits = [{"commit": {"message": message}}]
        return self.reply("commit", head)

    def request(self, method, path, data=None):
        if path == "pulls":
            interrupted = "pr" in self.interrupt
            self.interrupt.discard("pr")
            pr = super().request(method, path, data)
            head = pr["head"]["sha"]
            base = pr["base"]["sha"]
            pr["merge_commit_sha"] = self.git(
                "commit-tree", self.git("rev-parse", head + "^{tree}"),
                "-p", base, "-p", head, "-m", "candidate")
            if interrupted:
                raise TimeoutError
            return pr
        if path.startswith("git/commits/"):
            sha = path.split("/")[-1]
            if sha.startswith("merged"):
                return {"tree": self.request("GET", "git/commits/" + self.submissions[-1])["tree"],
                        "parents": [{"sha": x} for x in self.parents[sha]]}
            return {
                "message": self.git("show", "-s", "--format=%B", sha),
                "parents": [{"sha": p} for p in self.git("show", "-s", "--format=%P", sha).split()],
                "tree": {"sha": self.git("rev-parse", sha + "^{tree}")},
            }
        if path == "check-runs":
            run = dict(data, app={"id": self.publisher})
            self.checks.setdefault(data["head_sha"], []).append(run)
            return self.reply("publish", run)
        if path.endswith("/check-runs"):
            return {"check_runs": list(self.checks.get(path.split("/")[1], []))}
        return super().request(method, path, data)


class TestSubmission(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.git("init", "-q")
        (self.project / "x").write_text("original")
        self.git("add", "x")
        self.git("commit", "-qm", "base")
        self.remote = CandidateRemote(self.project)
        self.addCleanup(self.remote.close)
        self.flow = tracker.Tracker(self.root / "state", self.remote,
                                    checks=dict.fromkeys(tracker.GATES, 17))
        self.task = "F-build"
        self.flow.sync(self.task, "Example task")
        self.flow.start(self.task, "feat")
        (self.project / "x").write_text("after")
        data = self.git("diff", "--binary")
        (self.project / "x").write_text("unrelated dirty edit")
        self.patch = self.root / "job.patch"
        self.patch.write_bytes(data)
        self.entry = dict(status="review", patch=str(self.patch), files=["x"],
                          sha256=hashlib.sha256(data).hexdigest())
        self.row = dict(status="passed", history=[self.entry])
        self.state = dict(head=self.remote.refs["staging"], revision="a"*64,
                          tasks={self.task: self.row})

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
             "-c", "core.hooksPath=/dev/null", *args], cwd=self.project)

    def submit(self, paths=("x",)):
        return self.flow.submit(
            self.task, project=self.project, state=self.state, allowed_paths=paths,
            scope="Change x", evidence="Independent review", risks="Small", missing="CI")

    def test_lost_commit_then_stale_head(self):
        self.remote.interrupt.add("commit")
        with self.assertRaises(TimeoutError):
            self.submit()
        result = self.submit()
        self.assertEqual(self.submit()["pr"], result["pr"])
        head = self.flow.submitted_head(self.task, self.entry["sha256"])
        self.assertEqual(self.remote.submissions, [head])
        self.assertEqual(self.remote.git("show", head + ":x"), "after")
        self.assertEqual(self.git("show", ":x"), b"original")
        self.assertEqual((self.project / "x").read_text(), "unrelated dirty edit")
        self.assertEqual(len(self.remote.pulls), 1)
        self.assertIn("Refs #7", self.remote.pulls[0]["body"])
        self.assertEqual(self.flow.candidate(self.task)["head"], head)
        self.remote.refs["feat/F-build"] = self.state["head"]
        with self.assertRaises(tracker.Blocked):
            self.submit()
        with self.assertRaises(tracker.Blocked):
            self.flow.candidate(self.task)
        self.assertEqual(self.remote.submissions, [head])

    def test_denies_scope_tampering_and_unreviewed_patches(self):
        with self.assertRaises(tracker.Blocked):
            self.submit(["other"])
        self.row["status"] = "review"
        with self.assertRaises(tracker.Blocked):
            self.submit()
        self.row["status"] = "passed"
        self.patch.write_bytes(b"tampered")
        with self.assertRaises(tracker.Blocked):
            self.submit()
        self.assertEqual(self.remote.submissions, [])

    def test_lost_pr_and_check_response_then_missing_link(self):
        self.remote.interrupt.add("pr")
        with self.assertRaises(TimeoutError):
            self.submit()
        self.submit()
        self.assertEqual(len(self.remote.pulls), 1)
        candidate = self.flow.candidate(self.task)
        report = dict(mode="verified", gates=dict.fromkeys(tracker.GATES, "passed"),
                      revision=dict(candidate, policy="policy", acceptance="pin"))
        self.remote.interrupt.add("publish")
        with self.assertRaises(TimeoutError):
            self.flow.publish(self.task, report, "policy", "pin")
        self.flow.publish(self.task, report, "policy", "pin")
        self.assertEqual(len(self.remote.checks[candidate["candidate"]]), 5)
        self.remote.pulls[0]["body"] = "<!-- agentc:F-build:feat -->"
        with self.assertRaises(tracker.Blocked):
            self.flow.candidate(self.task)

    def test_check_run_pagination_reconciles_second_page(self):
        api = tracker.GitHub("org/demo", "P1", authorize=lambda *a: True)
        with patch.object(api, "_call", side_effect=[
                {"total_count": 101, "check_runs": list(range(100))},
                {"total_count": 101, "check_runs": [100]}]) as call:
            result = api.request("GET", "commits/abc/check-runs")
            self.assertEqual(result["check_runs"], list(range(101)))
            self.assertTrue(call.call_args.args[1].endswith("per_page=100&page=2"))

    def test_rejects_deleted_or_executable_paths_before_commit(self):
        for data in (b"diff --git a/x b/x\nold mode 100644\nnew mode 100755\n",
                     b"diff --git a/x b/x\ndeleted file mode 100644\n"
                     b"--- a/x\n+++ /dev/null\n@@ -1 +0,0 @@\n-original\n"
                     b"\\ No newline at end of file\n"):
            self.patch.write_bytes(data)
            self.entry["sha256"] = hashlib.sha256(data).hexdigest()
            with self.assertRaises(tracker.Blocked):
                self.submit()
        self.assertEqual(self.remote.submissions, [])

    def test_graphql_compare_and_swap_and_scope(self):
        api = tracker.GitHub("org/demo", "P1", authorize=lambda *a: True)
        head = self.state["head"]
        with patch("subprocess.run") as run:
            for branch in ("staging", "main", "feat/../bad", "release/F"):
                with self.assertRaises(PermissionError):
                    api.create_commit(branch, head, "example", {"x": b"after"})
            run.assert_not_called()
            run.return_value.stdout = json.dumps(
                {"data": {"createCommitOnBranch": {"commit": {"oid": "b"*40}}}})
            api.create_commit("feat/F-build", head, "example", {"x": b"after"})
            payload = json.loads(run.call_args.kwargs["input"])["variables"]["input"]
            self.assertEqual(payload["expectedHeadOid"], head)
            self.assertEqual(payload["branch"]["repositoryNameWithOwner"], "org/demo")
            self.assertEqual(payload["fileChanges"]["additions"],
                             [{"path": "x", "contents": "YWZ0ZXI="}])
