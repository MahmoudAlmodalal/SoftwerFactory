import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import policy
import recovery


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name) / "app"
        project.mkdir()
        self.gate = policy.Policy(Path(tmp.name) / "store", project)
        self.gate.configure("owner", "v1")

    def trial(self, sql, **kwargs):
        return recovery.rehearse(self.gate, "owner", sql, **kwargs)

    def test_partial_failure_restored(self):
        report = self.trial("CREATE TABLE extra(id); INSERT INTO missing VALUES(10);")
        self.assertEqual(report["status"], "failed")
        self.assertTrue(report["restored"])
        self.assertTrue(report["backup_verified"])

    def test_destructive_scope(self):
        sql = "DELETE FROM items;"
        report = self.trial(sql)
        self.assertTrue(report["backup_verified"])
        self.assertEqual(report["status"], "blocked")
        self.gate.approve("owner", "migration", report["target"], report["revision"])
        success = self.trial(sql, irreversible=True)
        self.assertEqual(success["status"], "passed")
        self.assertTrue(success["restored"])
        self.assertEqual(success["rows_after"], 0)
        self.assertEqual(self.trial("DROP TABLE items;")["status"], "blocked")

    def test_external_database_forbidden(self):
        outside = self.gate.vault / "outside.db"
        report = self.trial(f"ATTACH DATABASE '{outside}' AS other")
        self.assertNotEqual(report["status"], "passed")
        self.assertFalse(outside.exists())
