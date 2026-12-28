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
