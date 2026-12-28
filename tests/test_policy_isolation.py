import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import isolation
import policy


class IsolationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.work = self.base / "work"
        self.work.mkdir()

    def worker(self, code, timeout=3):
        return isolation.run(self.work, ["/usr/bin/python3", "-c", code], timeout)

    def test_project_boundaries(self):
        other = self.base / "other"
        other.mkdir()
        a, b = [policy.Policy(self.base / "store", p) for p in (self.work, other)]
        for gate in (a, b):
            gate.configure("owner", "1")
        action = ("owner", "dependency", "lib", "rev")
        a.approve(*action)
        self.assertFalse(b.request(*action)["allowed"])
        files = [a.vault / "secret", b.vault / "tests", other / "data"]
        for i, path in enumerate(files):
            path.write_text("marker" + str(i))
        (self.work / "link").symlink_to(files[1])
        with patch.dict(os.environ, {"PRIVATE": "marker3"}):
            report = self.worker(f"""
import os
assert "PRIVATE" not in os.environ
for path in {[str(p) for p in files] + ["link"]}:
    try: open(path)
    except (PermissionError, FileNotFoundError): continue
    raise AssertionError()
print("marker4")
open("result","w").write("ok")
""")
        self.assertEqual(report["status"], "passed", report)
        self.assertEqual((self.work / "result").read_text(), "ok")
        ref = a.record("worker", report["status"])
        self.assertNotIn(ref, json.dumps(b.audit()))
        self.assertNotIn("marker", json.dumps([a.audit(), b.audit(), report]))

    def test_limits(self):
        outside = self.base / "outside"
        result = self.worker(f"""
import socket
try: open({str(outside)!r}, "w")
except (PermissionError, FileNotFoundError): pass
else: raise AssertionError()
try: socket.socket()
except (PermissionError, FileNotFoundError): pass
else: raise AssertionError()
""")
        self.assertEqual(result["status"], "passed", result)
        self.assertFalse(outside.exists())
        self.assertEqual(self.worker("while True: pass", 0.25)["status"], "timeout")
        self.assertEqual(self.worker("bytearray(1024**3)")["status"], "failed")
