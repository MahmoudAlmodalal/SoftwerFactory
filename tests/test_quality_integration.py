import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
from policy import Policy
import quality
from quality_provider import LocalProvider


def check(code):
    return ["/usr/bin/python3", "-I", "-S", "-c",
            "import json, os; from pathlib import Path\n" + code]


class LocalGateTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=local@example.org",
             "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
            cwd=self.repo, text=True).strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "staging")
        self.policy = Policy(Path(tmp.name) / "vault", self.repo)
        self.value = self.repo / "settings.json"
        self.value.write_text('{"capacity": 0}\n')
        app = self.repo / "app.py"
        app.write_text("import json\nprint(json.load(open('settings.json'))['capacity'])\n")
        app.chmod(0o700)
        self.git("add", ".")
        self.git("commit", "-qm", "before")
        self.base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "feat")
        self.value.write_text('{"capacity": 1}\n')
        self.git("commit", "-qam", "after")
        self.head = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "staging")
        self.git("merge", "--no-ff", "-qm", "candidate", "feat")
        self.revision = dict(base=self.base, head=self.head, policy="v1",
                             candidate=self.git("rev-parse", "HEAD"))
        self.contract = dict(
            developer="worker", evaluator="operator", platform="cli", preview=False,
            workflow="pilot", risks=[], requirements={"R": "capacity must equal one"},
            exemptions={k: "Small single-process CLI" for k in (
                "types", "build", "integration", "dependencies", "accessibility", "performance")},
            cases=[dict(requirement="R", data="capacity", expected=1)])
        self.commands = {
            "format": check("assert open('app.py').read().endswith('\\n')"),
            "lint": check("import ast; ast.parse(open('app.py').read())"),
            "unit": check("assert type(json.load(open('settings.json'))['capacity']) is int"),
            "regression": check("assert json.load(open('settings.json'))['capacity'] > 0"),
            "secrets": check("assert not any(b'AGENTC_TEST_SECRET=' in f.read_bytes() "
                             "for f in Path('.').iterdir())"),
            "journey": check("assert os.access('app.py', os.X_OK) and not Path('.git').exists()"),
            "command": ["/usr/bin/python3", "-I", "-S", "app.py"],
        }
        self.reviews = []
        self.seal()

    def seal(self):
        public = quality.seal(self.policy, self.contract, self.base, self.head, self.provider())
        self.revision["acceptance"] = public["acceptance"]

    def review(self, revision, role, requirements):
        self.reviews.append(role)
        return dict(revision=revision, role=role, session="reviewer",
                    verdict="approved", findings=[])

    def provider(self):
        return LocalProvider(
            self.repo, "operator", self.revision.copy, self.commands,
            lambda files, req, data: json.loads(files["settings.json"])[data],
            self.review, fixture_only=True)

    def verify(self):
        return quality.verify(self.policy, self.revision.copy(), 1, self.provider())

    def test_real_merge_with_external_commands_and_untrusted_worktree_changes(self):
        self.value.write_text("uncommitted changes")
        self.commands["format"][-1] += "\nPath('app.py').unlink()"
        report = self.verify()
        self.assertEqual(report["gates"], dict.fromkeys(quality.CHECKS, "passed"))
        self.assertTrue(report["merge_allowed"])
        self.assertEqual(report["mode"], "fixture")
        self.assertEqual(self.reviews, ["combined"])
        self.assertTrue((self.repo / "app.py").exists())
        self.assertEqual(self.value.read_text(), "uncommitted changes")

    def test_missing_and_failed_checks_defer_review(self):
        self.commands["lint"] = check("raise ValueError('private detail')")
        del self.commands["secrets"]
        report = self.verify()
        self.assertFalse(report["merge_allowed"])
        self.assertNotIn("private detail", str(report))
        self.assertIn("lint", report["failed"]["code"])
        self.assertIn("secrets", report["failed"]["security"])
        self.assertFalse(self.reviews)

    def test_reject_absent_stale_and_nonindependent_review(self):
        independent = self.review
        for change in (None, {"role":"spec"}, {"revision":{}}, {"session":"WORKER"}):
            self.review = None if change is None else lambda *a: dict(independent(*a), **change)
            self.assertIn("combined", self.verify()["failed"]["acceptance"])

    def test_unsupported_preview_and_stale_parents(self):
        self.contract["preview"] = True
        self.seal()
        self.assertIn("preview", self.verify()["failed"]["product"])
        self.revision.update(head=self.base, base=self.head)
        self.assertEqual(self.verify()["status"], "stale")
        self.assertFalse(self.reviews)

    def test_reject_ref_names_links_and_relative_commands(self):
        with self.assertRaises(ValueError):
            self.provider().scenario("HEAD", "R", "capacity")
        (self.repo / "alias").symlink_to("settings.json")
        self.git("add", "alias")
        self.git("commit", "-qm", "link")
        with self.assertRaises(ValueError):
            self.provider().scenario(self.git("rev-parse", "HEAD"), "R", "capacity")
        self.commands["unit"] = ["./candidate-test"]
        with self.assertRaises(ValueError):
            self.provider()

    def test_factory_mode_checks_both_fixed_links_without_following_them(self):
        skill = self.repo / "skills/agentc/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("Approved source")
        for host in (".agents", ".claude"):
            alias = self.repo / host / "skills/agentc"
            alias.parent.mkdir(parents=True)
            alias.symlink_to("../../skills/agentc")
        self.git("add", ".")
        self.git("commit", "-qm", "factory")
        commit = self.git("rev-parse", "HEAD")
        with self.assertRaises(ValueError):
            self.provider().scenario(commit, "R", "capacity")
        provider = LocalProvider(
            self.repo, "operator", self.revision.copy, {},
            lambda files, *_: files, fixture_only=True, factory_aliases=True)
        snapshot = provider.scenario(commit, "R", None)
        self.assertEqual(snapshot["skills/agentc/SKILL.md"], b"Approved source")
        self.assertNotIn(".claude/skills/agentc", snapshot)
        self.assertNotIn(".agents/skills/agentc", snapshot)
        extra = self.repo / "extra"
        extra.symlink_to("skills/agentc")
        self.git("add", "extra")
        self.git("commit", "-qm", "unexpected link")
        with self.assertRaises(ValueError):
            provider.scenario(self.git("rev-parse", "HEAD"), "R", None)
        extra.unlink()
        for replacement in (None, "../../../other", "regular"):
            alias.unlink(missing_ok=True)
            if replacement == "regular":
                alias.write_text("../../skills/agentc")
            elif replacement:
                alias.symlink_to(replacement)
            self.git("add", "-A")
            self.git("commit", "-qm", "untrusted alias")
            with self.assertRaises(ValueError):
                provider.scenario(self.git("rev-parse", "HEAD"), "R", None)
