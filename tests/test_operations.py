"""Run real Git, SQLite and filesystem operations with synthetic review/remote inputs."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/agentc/scripts"))
import delivery
import operations
import quality
import recovery
import tracker
from policy import Policy
from test_quality_provider import Provider
from test_tracker_integration import CandidateRemote


class ReleaseRemote(CandidateRemote):
    def request(self, method, path, data=None):
        if method == "PUT" and path.endswith("/merge"):
            pr = self.pulls[0]
            commit = self.git("commit-tree", self.git("rev-parse", data["sha"] + "^{tree}"),
                              "-p", self.refs["main"], "-p", data["sha"], "-m", "release")
            pr.update(merged=True, state="closed", merge_commit_sha=commit)
            self.refs["main"] = commit
            self.merges.append(data)
            return {"merged": True, "sha": commit}
        return super().request(method, path, data)


class ReleaseFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        project = self.root / "repo"
        project.mkdir()
        self.project = project

    def prepare_release(self, files):
        project = self.project
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        if (project / "package.json").exists():
            subprocess.run(["git", "add", "package.json"], cwd=project, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
                        "commit", "--allow-empty", "-qm", "base"], cwd=project, check=True)
        self.remote = ReleaseRemote(project)
        self.addCleanup(self.remote.close)
        self.policy = Policy(self.root / "store", project)
        self.policy.configure("owner", "v1")
        self.page = files["index.html"]
        git = self.remote.git
        git("read-tree", self.remote.refs["main"])
        for name in delivery.SITE_FILES:
            blob = git("hash-object", "-w", "--stdin", data=files[name])
            git("update-index", "--add", "--cacheinfo", "100644", blob, "handover/" + name)
        base = self.remote.refs["main"]
        head = git("commit-tree", git("write-tree"), "-p", base, "-m", "prepare")
        self.remote.refs["staging"] = head
        self.flow = tracker.Tracker(self.root / "tracker", self.remote,
                                    checks=dict.fromkeys(tracker.GATES, 17), owners=["owner"])
        self.flow.sync("R2", "Release 2")
        self.flow.pull("R2", "release", scope="Release 2", evidence="Before staging",
                       risks="Migration", missing="Checks")
        self.flow.protect()
        self.remote.reviews.append(dict(user=dict(type="User", login="owner"),
                                        state="APPROVED", commit_id=head))
        revision = self.flow.release_candidate("R2")

        expected = self.page.decode()
        repository = self.remote.gitdir

        class Evaluator(Provider):
            def scenario(self, version, requirement, data):
                if version == "broken":
                    return "Missing page"
                if version == "reference":
                    return expected
                return delivery.site(repository, version)["index.html"]

            def check(self, candidate, name):
                return candidate == revision["candidate"]

        self.provider = Evaluator()
        contract = dict(developer="worker", evaluator="external", workflow="pilot", risks=[],
                        exemptions={}, platform="web", preview=False, requirements={"R": "page"},
                        cases=[dict(requirement="R", data="private", expected=expected)])
        self.pin = quality.seal(self.policy, contract, "broken", "reference",
                                self.provider)["acceptance"]
        self.provider.revision = dict(revision, acceptance=self.pin, policy="v1")
        snapshot = self.root / "demo.db"
        with closing(sqlite3.connect(snapshot)) as db:
            db.executescript("CREATE TABLE items(id PRIMARY KEY); INSERT INTO items VALUES(1)")
        sql = "CREATE TABLE changes(version INTEGER)"
        self.policy.approve("owner", "rehearsal", *recovery.snapshot_scope(snapshot, sql))
        self.migration = recovery.rehearse_snapshot(self.policy, "owner", snapshot, sql)
        self.checks = operations.StaticChecks(delivery.digest(self.page))

    def stage(self, checks=None):
        return operations.stage_candidate(
            self.remote.gitdir, 2, self.policy, self.flow, "R2", self.provider, self.pin,
            self.migration, checks or self.checks, attempt=1)


class ReleaseTests(ReleaseFixture):
    def setUp(self):
        super().setUp()
        files = {name: name.encode() for name in delivery.SITE_FILES}
        files["index.html"] = b"<h1>Release 2</h1>"
        self.prepare_release(files)

    def test_candidate_to_approved_artifact_and_clean_install(self):
        package, report = self.stage()
        self.assertFalse(self.remote.checks)
        self.flow.publish("R2", report, "v1", self.pin)
        merge = delivery.request_release(self.flow, "R2", package, lambda _: 2,
                                         repository=self.remote.gitdir, policy="v1")
        target = delivery.Target(self.policy)
        with self.assertRaises(PermissionError):
            target.deploy("owner", package, merge)
        self.assertFalse(self.remote.merges)
        digest = delivery.digest(package)
        self.policy.approve("owner", "deploy", "test", digest)
        receipt = target.deploy("owner", package, merge)
        self.assertEqual(receipt["release"], digest)
        self.assertEqual(self.remote.merges, [dict(sha=self.remote.refs["staging"],
                                                   merge_method="merge")])
        self.assertEqual((target.active_path() / "index.html").read_bytes(), self.page)
        artifact = self.root / "release.json"
        artifact.write_bytes(package)
        cmd = [str(ROOT / "agentc"), "release", "inspect", str(artifact), "--json", "--sha256"]
        self.assertEqual(json.loads(subprocess.check_output(cmd + [digest]))["release"], digest)
        bad = subprocess.run(cmd + ["a" * 64], capture_output=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertNotIn(b"private", bad.stderr)

    def test_stale_policy_or_candidate_rejected_at_end(self):
        def change_candidate(package):
            self.remote.refs["staging"] = self.remote.refs["main"]
            return self.checks(package)

        head = self.remote.refs["staging"]
        with self.assertRaises(tracker.Blocked):
            self.stage(change_candidate)
        self.remote.refs["staging"] = head

        def change_policy(package):
            self.policy.configure("owner", "v2")
            return self.checks(package)

        with self.assertRaises(PermissionError):
            self.stage(change_policy)
        self.assertFalse(self.remote.merges)

    def test_untrusted_or_changed_evidence_cannot_stage(self):
        for pin, limit in (("0"*64, 1000), (delivery.digest(self.page), 2)):
            with self.assertRaises(ValueError):
                self.stage(operations.StaticChecks(pin, max_bytes=limit))
        self.provider.fixture_only = True
        with self.assertRaises(PermissionError):
            self.stage()
        self.provider.fixture_only = False
        self.migration["rows_after"] += 1
        with self.assertRaises(PermissionError):
            self.stage()


class OfflineOperations(unittest.TestCase):
    def test_rehearsal_is_offline_and_disposable(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = subprocess.check_output([str(ROOT / "agentc"), "release", "rehearse",
                                           "--json"], cwd=tmp)
            self.assertEqual(list(Path(tmp).iterdir()), [])
            result = json.loads(raw)
            self.assertEqual(result, dict(mode="fixture", status="passed", deployments=2,
                                          response_recovered=True, database_restored=True,
                                          rollback_verified=True, incidents=1, failures=2,
                                          incident_closed=True))

    def test_text_only_page_policy(self):
        marker = "<h1>Release 1</h1>"
        self.assertTrue(operations._static_page(marker, 1))
        for extra in ("<script/>", "<a href='https://example.test'/>", marker,
                      "<div onclick='x()'/>", "<!DOCTYPE foo>", "<broken"):
            self.assertFalse(operations._static_page(marker + extra, 1))
