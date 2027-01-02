import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Qualification(unittest.TestCase):
    def test_two_projects_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [sys.executable, str(ROOT / "qualify.py"), "--output", tmp]
            first = json.loads(subprocess.check_output(cmd))
            self.assertEqual(first["projects"], ["new", "existing"])
            self.assertEqual(first["decision"], "hold")
            self.assertIn("subscription-benchmark", first["pending"])
            self.assertTrue(first["protected_sources_unchanged"])
            self.assertTrue(first["repeatable"])
            self.assertTrue(Path(tmp, "agentc.zip").is_file())

    def test_doctor_next_steps_follow_what_is_missing(self):
        sys.path.insert(0, str(ROOT))
        import qualify

        ready = dict(decision="READY-FOR-REVIEW",
                     hosts=dict(ready=True, reason=None, ambiguous_billing=False,
                                hosts={"claude": dict(installed=True)}),
                     runtime=dict(gallery={"node": True, "chromium": True}))
        self.assertEqual(qualify.next_steps(ready), [])
        missing = dict(decision="HOLD",
                       hosts=dict(ready=False, reason="missing_enforcement",
                                  ambiguous_billing=True,
                                  hosts={"claude": dict(installed=False)}),
                       runtime=dict(gallery={"node": True, "chromium": False}))
        steps = qualify.next_steps(missing)
        self.assertEqual(len(steps), 5)
        self.assertIn("Claude Code", steps[0])
        self.assertIn("--clean-billing", steps[1])
        self.assertIn("HOLD", steps[-1])

    def test_independent_digest_bound_receipts(self):
        import qualify
        import io
        import zipfile

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for name in ("LICENSE", "CHANGELOG.md", "CONTRIBUTING.md", "docs/setup.md"):
                archive.writestr(name, "example")

        def receipt(digest, key):
            return dict(digest=digest, requirement=key, author="worker", reviewer="owner",
                        checks=dict.fromkeys(qualify.REQUIREMENTS[key], True))

        bundle = buffer.getvalue()
        self.assertFalse(qualify.pending(bundle, receipt))
        for bad in (dict(digest="stale"), dict(reviewer="worker"), dict(reviewer="Worker"),
                    dict(reviewer="  "), dict(checks=None), dict(checks={})):
            self.assertEqual(
                set(qualify.pending(bundle, lambda d, k: dict(receipt(d, k), **bad))),
                set(qualify.REQUIREMENTS),
            )
