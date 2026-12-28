import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class Entry(unittest.TestCase):
    def test_entry(self):
        with TemporaryDirectory() as tmp:
            for host in (".agents", ".claude"):
                cmd = [
                    sys.executable,
                    host + "/skills/agentc/scripts/agentc.py",
                    "--project",
                    tmp,
                ]

                def call(*options, cmd=cmd):
                    return json.loads(subprocess.check_output([*cmd, *options]))

                self.assertIn("new", call()["menu"])
                Path(tmp, "README.md").touch()
                self.assertIn("existing", call()["menu"])
                self.assertEqual(
                    call("--request", "أصلح مشكلة تسجيل الدخول")["answers"]["mode"],
                    "repair",
                )
                self.assertFalse(Path(tmp, ".agentc").exists())
                Path(tmp, "README.md").unlink()
