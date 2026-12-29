"""Exercise real files in a private local target with synthetic merge evidence."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import delivery
from policy import Policy


class LocalDelivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "repo"
        self.project.mkdir()
        self.policy = Policy(Path(tmp.name) / "store", self.project)
        self.policy.configure("owner", "v1")
        self.git("init", "-q")
        self.health = Mock(return_value=True)
        self.target = delivery.Target(self.policy, health=self.health)
        self.restore = dict(
            status="passed", target="sqlite:items", restored=True,
            backup_verified=True, rows_before=1, rows_after=1, revision="a"*64,
            reference=self.policy.record("migration", "passed"),
        )

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Test",
             "-c", "user.email=demo@example.test", *args], cwd=self.project,
        ).decode().strip()

    def release(self, version):
        folder = self.project / "handover"
        folder.mkdir(exist_ok=True)
        for name in delivery.SITE_FILES:
            (folder / name).write_text(
                f"<h1>Release {version}</h1>" if name == "index.html" else name)
        self.git("add", "handover")
        self.git("commit", "-qm", f"release {version}")
        sha = self.git("rev-parse", "HEAD")
        revision = dict(head=sha, base="c"*40, candidate=sha, acceptance="b"*64, policy="v1")
        gates = dict(mode="verified", merge_allowed=True, revision=revision,
                     gates=dict.fromkeys(delivery.GATES, "passed"))
        package = delivery.stage(
            self.project, version, gates, self.restore,
            lambda blob: dict(release=delivery.digest(blob),
                              checks=dict.fromkeys(delivery.CHECKS, "passed")),
        )
        release = delivery.digest(package)
        self.policy.approve("owner", "deploy", "test", release)
        merge = Mock(return_value=dict(merged=sha, parents=[revision["base"], sha],
                                       version=version))
        return package, release, merge

    def test_health_failure_then_retry_and_rollback_verify_actual_bytes(self):
        one, first, merge1 = self.release(1)
        self.target.deploy("owner", one, merge1)
        original = self.target.active_path()
        self.health.assert_called_once_with(original, first)
        two, second, merge2 = self.release(2)
        self.health.return_value = False
        with self.assertRaises(RuntimeError):
            self.target.deploy("owner", two, merge2)
        self.assertEqual(self.target.live(), first)
        with self.assertRaises(PermissionError):
            delivery.Target(self.policy).deploy("owner", two, merge2)
        self.health.return_value = True
        target = delivery.Target(self.policy, health=self.health)
        self.assertEqual(target.deploy("owner", two, merge2)["release"], second)
        merge2.assert_called_once()
        self.assertEqual((target.active_path() / "index.html").read_text(), "<h1>Release 2</h1>")
        self.policy.approve("owner", "rollback", "test", second + "->" + first)
        self.health.return_value = False
        with self.assertRaises(RuntimeError):
            target.rollback("owner", first)
        self.assertEqual(target.live(), second)
        self.health.return_value = True
        target.rollback("owner", first)
        self.assertEqual(target.active_path(), original)
        (original / "index.html").write_text("tampered")
        with self.assertRaises(ValueError):
            target.live()

    def test_changed_policy_invalidates_package_even_when_deployment_reapproved(self):
        package, release, merge = self.release(1)
        self.policy.configure("owner", "v2")
        self.policy.approve("owner", "deploy", "test", release)
        with self.assertRaises(PermissionError):
            self.target.deploy("owner", package, merge)
        merge.assert_not_called()
        self.assertIsNone(self.target.live())

    def test_changing_policy_during_probe_cannot_activate_an_old_candidate(self):
        package, release, merge = self.release(1)
        def reapprove(path, digest):
            self.policy.configure("owner", "v2")
            self.policy.approve("owner", "deploy", "test", digest)
            return True
        self.health.side_effect = reapprove
        with self.assertRaises(PermissionError):
            self.target.deploy("owner", package, merge)
        self.assertIsNone(self.target.live())
        merge.assert_called_once()

    def test_pending_merge_uses_lookup_and_never_replays(self):
        package, release, merge = self.release(1)
        merge.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.target.deploy("owner", package, merge)
        target = delivery.Target(self.policy, health=self.health)
        with self.assertRaises(RuntimeError):
            target.deploy("owner", package, merge)
        with self.assertRaises(ValueError):
            target.reconcile("owner", package, lambda rev: dict(merge.return_value, version=True))
        receipt = target.reconcile("owner", package, lambda rev: merge.return_value)
        self.assertEqual(receipt["release"], release)
        self.assertEqual(target.live(), release)
        merge.assert_called_once()

    def test_tampering_during_probe_prevents_activation(self):
        package, _, merge = self.release(1)
        def alter(path, release):
            (path / "extra").write_text("unreviewed")
            return True
        self.health.side_effect = alter
        with self.assertRaises(ValueError):
            self.target.deploy("owner", package, merge)
        self.assertIsNone(self.target.active_path())

    def test_snapshot_digest_is_retained_and_unproved_evidence_blocks_merge(self):
        self.restore["snapshot_sha256"] = "f"*64
        package, _, merge = self.release(1)
        self.assertEqual(json.loads(package)["migration"]["snapshot_sha256"], "f"*64)
        with self.assertRaises(ValueError):
            self.target.deploy("owner", package, merge)
        merge.assert_not_called()


    def test_restore_missing_active_installation_requires_separate_grant(self):
        package, release, merge = self.release(1)
        self.target.deploy("owner", package, merge)
        active = self.target.active_path()
        active.rename(self.project.parent / "old-installation")
        with self.assertRaises(PermissionError):
            self.target.restore_installation("owner", release)
        self.policy.approve("owner", "restore", "test", release)
        self.assertEqual(self.target.restore_installation("owner", release), active)
        self.assertEqual(self.target.live(), release)
        (active / "index.html").write_text("unexpected")
        with self.assertRaises(ValueError):
            self.target.restore_installation("owner", release)
        self.assertEqual((active / "index.html").read_text(), "unexpected")
        merge.assert_called_once()
