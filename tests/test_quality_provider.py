import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import quality
from policy import Policy


class Provider:
    identity = "external"
    isolated = True
    removed = False
    errors = []
    sessions = 0

    def scenario(self, version, requirement, data):
        return [201, 201] if version == "broken" else [201, 409]

    def check(self, candidate, name):
        return candidate == "test-merge"

    def current(self):
        return self.revision.copy()

    def page_errors(self, candidate):
        return self.errors

    def review(self, candidate, role, requirements):
        self.sessions += 1
        return dict(session=role, verdict="approved", findings=[])

    @contextmanager
    def preview(self, candidate):
        self.removed = False
        try:
            yield self
        finally:
            self.removed = True

    def redacted_screenshot(self):
        return b"synthetic"


class QualityProviderTest(unittest.TestCase):
    def test_isolated_candidate_check(self):
        command = ["/usr/bin/python3", "-I", "-S", "-c", "assert open('x').read() == 'fixed'"]
        self.assertFalse(quality.isolated_check({"x": b"broken"}, command))
        self.assertTrue(quality.isolated_check({"x": b"fixed"}, command))

    def test_hidden_acceptance_and_preview(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "repo"
        project.mkdir()
        policy = Policy(project.parent / "private", project)
        provider = Provider()
        contract = dict(
            developer="dev", evaluator=provider.identity, workflow="full", risks=["ui"],
            exemptions={}, platform="web", preview=True, requirements={"R": "reserve once"},
            cases=[dict(requirement="R", data="hidden", expected=[201, 409])],
        )
        with self.assertRaises(ValueError):
            quality.seal(policy, contract, "fixed", "reference", provider)
        public = quality.seal(policy, contract, "broken", "reference", provider)
        self.assertNotIn("hidden", str(public))
        version = dict(head="head", base="base", candidate="test-merge", policy="p",
                       acceptance=public["acceptance"])
        provider.revision = version.copy()
        provider.errors = ["private"]
        failed = quality.verify(policy, version, 1, provider)
        self.assertEqual(failed["status"], "repair")
        self.assertTrue(provider.removed)
        self.assertNotIn("private", str(failed))
        self.assertEqual(provider.sessions, 0)
        provider.errors = []
        report = quality.verify(policy, version, 2, provider)
        self.assertEqual(report["mode"], "verified")
        self.assertTrue(report["merge_allowed"])
        self.assertEqual(provider.sessions, 3)
        provider.revision["base"] = "updated"
        self.assertFalse(quality.verify(policy, version, 2, provider)["merge_allowed"])
