import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import delivery


class Site(unittest.TestCase):
    def test_stage_and_restore(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root).decode().strip()

            git("init", "-q")
            folder = root / "handover"
            folder.mkdir()
            for name in delivery.SITE_FILES:
                (folder / name).write_text("<h1>Release 2</h1>" if name == "index.html" else name)
            (folder / ".env").write_text("CUSTOMER")
            git("add", ".")
            git("-c", "user.email=test@example.org", "-c", "user.name=Test", "commit", "-qm", "site")
            sha = git("rev-parse", "HEAD")
            revision = dict(head=sha, base=sha, candidate=sha, acceptance="a"*64, policy="b"*64)
            quality = dict(mode="verified", merge_allowed=True, revision=revision,
                           gates=dict.fromkeys(delivery.GATES, "passed"))
            recovery = dict(status="passed", target="sqlite:items", backup_verified=True,
                            restored=True, reference="a"*32, revision="b"*64, rows_before=2, rows_after=2)
            def check(package):
                return dict(release=delivery.digest(package), checks=dict.fromkeys(delivery.CHECKS, "passed"))

            with self.assertRaises(ValueError):
                delivery.stage(root, 2, quality, recovery, lambda pkg: dict(check(pkg), release="wrong"))
            package = delivery.stage(root, 2, quality, recovery, check)
            self.assertNotIn(b"CUSTOMER", package)
            delivery.install(package, delivery.digest(package), root / "restored")
            self.assertEqual((root / "restored/TESTS.md").read_text(), "TESTS.md")
            tracker = Mock()
            tracker.pull.return_value = dict(branch="staging", base="main")
            tracker.candidate.return_value = dict(head=sha, base=sha, candidate=sha)
            tracker.merge.return_value = dict(merged=sha)
            merge = delivery.request_release(tracker, "T57", package, lambda _: 2, repository=root)
            self.assertEqual(merge(revision)["merged"], sha)
            tracker.merge.assert_called_once_with(
                "T57", tracker.candidate.return_value, policy="b"*64, acceptance="a"*64
            )
            with self.assertRaises(ValueError):
                delivery.request_release(
                    tracker, "T57", package, lambda _: 2, repository=root, policy="obsolete"
                )
