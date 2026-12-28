import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qualify import self_update


class SelfUpdate(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root).decode().strip()

    def change(self, path, text):
        entry = self.root / path
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(text)
        self.git("add", path)
        self.git("commit", "-qm", "Update " + path)
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q", "-b", "staging")
        self.git("config", "user.name", "Worker")
        self.git("config", "user.email", "worker@example.org")
        base = self.change("skills/agentc/SKILL.md", "Old")
        self.git("checkout", "-qb", "feat/T90")
        head = self.change("skills/agentc/SKILL.md", "New")
        self.pins = dict(head=head, candidate=head, base=base, policy="v1", acceptance="a"*64)
        self.gates = dict.fromkeys(
            ("code", "tests", "security", "acceptance", "product"), "passed"
        )

    def check(self, reviewer="owner", review=None):
        def evaluate(revision):
            self.assertEqual(
                self.git("show", revision["candidate"] + ":skills/agentc/SKILL.md"), "New"
            )
            return dict(mode="verified", revision=revision, merge_allowed=True, gates=self.gates)

        def approve(revision, files, sensitive):
            self.assertTrue(sensitive)
            return dict(reviewer=reviewer, revision=revision, verdict="approved")

        return self_update(self.root, "feat/T90", self.pins, author="worker", owner="owner",
                           evaluate=evaluate, review=review or approve)

    def test_branch_and_independent_gates(self):
        self.assertEqual(self.check()["files"], ["skills/agentc/SKILL.md"])
        for reviewer in ["worker", "Worker", "another-agent", ""]:
            with self.assertRaises(PermissionError):
                self.check(reviewer)
        self.gates["acceptance"] = "failed"
        with self.assertRaises(PermissionError):
            self.check()

    def test_policy_and_evaluator_edits_cannot_self_authorize(self):
        for name in ["policy.py", "quality.py"]:
            self.git("checkout", "-qb", "test/" + name[:-3], "staging")
            self.git("branch", "-f", "feat/T90", self.change("skills/agentc/scripts/" + name, "pass"))
            head = self.git("rev-parse", "HEAD")
            self.pins.update(candidate=head, head=head)
            with self.assertRaises(PermissionError):
                self.check()

    def test_stale_approval_and_moving_base(self):
        def stale(revision, files, sensitive):
            return dict(revision=dict(revision, policy="v0"), reviewer="owner", verdict="approved")

        with self.assertRaises(PermissionError):
            self.check(review=stale)

        def move(revision, files, sensitive):
            self.git("branch", "-f", "staging", "HEAD")
            return dict(revision=revision, reviewer="owner", verdict="approved")

        with self.assertRaises(ValueError):
            self.check(review=move)
        with self.assertRaises(ValueError):
            self.check()
