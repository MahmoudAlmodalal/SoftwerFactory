import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import recovery
from policy import Policy


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        project = self.root / "project"
        project.mkdir()
        self.policy = Policy(self.root / "store", project)
        self.policy.configure("owner", "v1")
        self.source = self.root / "input.db"
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("""
                CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT);
                INSERT INTO items(name) VALUES('private'),('other'),('draft');
                CREATE TABLE comments(id INTEGER REFERENCES items(id));
                INSERT INTO comments VALUES(1);
            """)
        self.original = self.source.read_bytes()

    def approve(self, sql, operation="rehearsal"):
        self.policy.approve("owner", operation, *recovery.snapshot_scope(self.source, sql))

    def run_sql(self, sql):
        return recovery.rehearse_snapshot(self.policy, "owner", self.source, sql)

    def test_additive_uses_real_rows_and_keeps_data_private(self):
        sql = "CREATE TABLE version_log(version INTEGER);"
        self.assertEqual(self.run_sql(sql)["status"], "blocked")
        self.approve(sql)
        report = self.run_sql(sql)
        self.assertEqual(report["status"], "passed", report)
        self.assertTrue(report["restored"])
        self.assertTrue(report["backup_verified"])
        self.assertEqual((report["rows_before"], report["rows_after"]), (3, 3))
        self.assertTrue(recovery.verify_receipt(self.policy, report))
        self.assertFalse(recovery.verify_receipt(self.policy, dict(report, rows_after=1)))
        self.assertFalse(recovery.verify_receipt(self.policy, dict(report, reference="../x")))
        for secret in ("private", sql, str(self.source)):
            self.assertNotIn(secret, json.dumps(report))
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertFalse(any(p.is_dir() for p in self.policy.vault.iterdir()))

    def test_destructive_operations_need_exact_additional_grant(self):
        sql = "DELETE FROM items WHERE id=2"
        self.approve(sql)
        self.assertEqual(self.run_sql(sql)["status"], "blocked")
        self.approve(sql, "migration")
        report = self.run_sql(sql)
        self.assertEqual(report["status"], "passed", report)
        self.assertEqual(report["rows_after"], 2)
        self.assertTrue(report["restored"])
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(self.run_sql(sql + ";")["status"], "blocked")
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("INSERT INTO items(name) VALUES('extra')")
        self.assertEqual(self.run_sql(sql)["status"], "blocked")

    def test_failed_migration_restores_and_cannot_qualify(self):
        for sql in ("CREATE TABLE extra(id); INSERT INTO missing VALUES(1);",
                    "DELETE FROM items WHERE id=1;", "ATTACH DATABASE 'other.db' AS other;"):
            with self.subTest(sql=sql):
                self.approve(sql)
                self.approve(sql, "migration")
                report = self.run_sql(sql)
                self.assertEqual(report["status"], "failed")
                self.assertTrue(report["restored"])
                self.assertFalse(recovery.verify_receipt(self.policy, report))
                self.assertEqual(self.source.read_bytes(), self.original)

    def test_lost_worker_never_skips_recovery(self):
        sql = "CREATE TABLE extra(id);"
        self.approve(sql)
        original = recovery._isolated_copy

        def interrupt(*args):
            return {"status": "timeout"} if len(args) > 3 else original(*args)

        with patch.object(recovery, "_isolated_copy", side_effect=interrupt):
            report = self.run_sql(sql)
        self.assertEqual(report["status"], "timeout")
        self.assertTrue(report["restored"])
        self.assertFalse(recovery.verify_receipt(self.policy, report))

    def test_refuse_unstable_or_invalid_images(self):
        sql = "CREATE TABLE extra(id);"
        alias = self.root / "alias"
        alias.symlink_to(self.source)
        with self.assertRaises(ValueError):
            recovery.snapshot_scope(alias, sql)
        self.source.write_bytes(b"not a database")
        self.approve(sql)
        report = self.run_sql(sql)
        self.assertEqual(report["status"], "failed")
        self.assertFalse(report["backup_verified"])
        Path(str(self.source) + "-wal").touch()
        with self.assertRaises(ValueError):
            self.run_sql(sql)
