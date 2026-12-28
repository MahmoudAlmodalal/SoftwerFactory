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
