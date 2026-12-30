"""Only throwaway keys and temporary stores. These cases never qualify a release."""
from contextlib import closing
import hashlib
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import evidence
import qualify

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
except ImportError:
    Ed25519PrivateKey = None


class Release(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(sorted(sum(qualify.TASKS.values(), [])),
                         [f"T{i:02d}" for i in range(1, 92)])
        with ZipFile(io.BytesIO(qualify.build())) as archive:
            manifest = json.loads(archive.read("inventory.json"))
            self.assertEqual(manifest["version"], qualify.VERSION)
            self.assertEqual(set(manifest["files"]), set(archive.namelist()) - {"inventory.json"})
            for name, digest in manifest["files"].items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
            self.assertTrue(archive.getinfo("agentc").external_attr >> 16 & 0o111)

    def test_extracted_archive_cannot_claim_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            with ZipFile(io.BytesIO(qualify.build())) as archive:
                archive.extractall(tmp)
            status = subprocess.check_output(["sh", str(Path(tmp) / "agentc"),
                                              "release", "status", "--json"])
            result = json.loads(status)
            self.assertEqual(result["decision"], "HOLD")
            self.assertIn("clean-source-revision", result["pending"])


@unittest.skipUnless(Ed25519PrivateKey, "Install cryptography for evidence verification")
class Ledger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        override = patch.object(evidence, "location", return_value=self.root)
        override.start()
        self.addCleanup(override.stop)
        self.keys = {r: Ed25519PrivateKey.generate() for r in ("author", "reviewer")}
        self.pins = {r: {r: k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()}
                     for r, k in self.keys.items()}
        self.pins["owner"] = "reviewer"
        self.write_pins()
        self.digest = "a" * 64
        self.commit = "b" * 40
        self.ledger = self.open()

    def open(self):
        return evidence.Registry(qualify.ROOT, self.digest, self.commit,
                                 qualify.REQUIREMENTS, qualify.TASKS)

    def write_pins(self):
        path = self.root / "keys.json"
        path.write_bytes(evidence.canonical(self.pins))
        path.chmod(0o600)

    def summary(self, key="live-host-validation", mode="live"):
        return evidence.canonical(dict(
            mode=mode, commit=self.commit, digest=self.digest, requirement=key,
            tested_at="2024-01-01T00:00:00Z",
            decision="ADVANCE" if key == "subscription-benchmark" else "PASS",
            artifacts={task: hashlib.sha256(task.encode()).hexdigest() for task in qualify.TASKS[key]},
        ))

    def receipt(self, key="live-host-validation", body=None, **kwargs):
        body = body or self.summary(key)
        row = dict(schema="agentc.evidence.v1", mode="live", digest=self.digest,
                   commit=self.commit, author="author", reviewer="reviewer",
                   requirement=key, tested_at="2024-01-01T00:00:00Z",
                   checks=dict.fromkeys(qualify.REQUIREMENTS[key], True),
                   tasks=qualify.TASKS[key], report_sha256=hashlib.sha256(body).hexdigest())
        row.update(kwargs)
        signatures = {r: k.sign(evidence.canonical(row)).hex() for r, k in self.keys.items()}
        return evidence.canonical(dict(result=row, **signatures))

    def test_replay_tamper_and_revision(self):
        self.ledger.record(self.receipt(), self.summary())
        self.assertEqual(list(self.ledger.read()), ["live-host-validation"])
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.record(self.receipt(), self.summary())
        another = json.loads(self.summary("license-review"))
        another["artifacts"]["T91"] = hashlib.sha256(b"T01").hexdigest()
        reused = evidence.canonical(another)
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.record(self.receipt("license-review", reused), reused)
        self.digest = "f" * 64
        self.assertFalse(self.open().read())
        self.digest, self.commit = "a" * 64, "d" * 40
        self.assertFalse(self.open().read())
        with closing(sqlite3.connect(self.ledger.db)) as db, db:
            db.execute("UPDATE evidence SET envelope=?", (self.receipt(),))
        with self.assertRaises(ValueError):
            self.ledger.read()

    def test_identity_and_scope(self):
        for override in [dict(mode="fixture"), dict(author="reviewer"), dict(tasks=[]),
                         dict(checks={}), dict(commit="c" * 40), dict(synthetic=True),
                         dict(tested_at="2999-01-01T00:00:00Z")]:
            with self.assertRaises(ValueError):
                self.ledger.record(self.receipt(**override), self.summary())
        with self.assertRaises(ValueError):
            self.ledger.record(self.receipt(), b"other")
        with self.assertRaises(PermissionError):
            self.ledger.record(self.receipt().replace(b"2024", b"2023"), self.summary())
        fixture = self.summary(mode="fixture")
        with self.assertRaises(ValueError):
            self.ledger.record(self.receipt(body=fixture), fixture)
        self.pins["reviewer"]["reviewer"] = self.pins["author"]["author"]
        self.write_pins()
        with self.assertRaises(PermissionError):
            self.open().record(self.receipt(), self.summary())

    def test_external_and_private_only(self):
        with self.assertRaises(PermissionError):
            evidence.Registry(self.root, self.digest, self.commit, {}, {})
        (self.root / "keys.json").chmod(0o644)
        with self.assertRaises(PermissionError):
            self.open()

    def test_protected_update_requires_designated_owner_on_record_and_read(self):
        group = "protected-self-update"
        receipt, summary = self.receipt(group), self.summary(group)
        del self.pins["owner"]
        self.write_pins()
        with self.assertRaises(PermissionError):
            self.ledger.record(receipt, summary)
        self.pins["owner"] = "reviewer"
        self.write_pins()
        self.ledger.record(receipt, summary)
        self.assertIn(group, self.ledger.read())
        self.pins["owner"] = "other"
        self.pins["reviewer"]["other"] = Ed25519PrivateKey.generate().public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw).hex()
        self.write_pins()
        with self.assertRaises(PermissionError):
            self.ledger.record(receipt, summary)
        with self.assertRaises(PermissionError):
            self.ledger.read()

    def test_complete_set_and_revocation(self):
        for group in qualify.REQUIREMENTS:
            self.ledger.record(self.receipt(group), self.summary(group))
        self.assertEqual(set(self.ledger.read()), set(qualify.REQUIREMENTS))
        self.pins["reviewer"].clear()
        self.write_pins()
        with self.assertRaises(KeyError):
            self.open().read()

    def test_available_profile_cannot_satisfy_original_or_cross_sign_hosts(self):
        checks, tasks = qualify.profile_requirements("available-hosts")
        ledger = evidence.Registry(qualify.ROOT, self.digest, self.commit, checks, tasks,
                                   profile="available-hosts")
        self.assertNotEqual(ledger.db, self.ledger.db)
        self.assertNotIn("T39", tasks["live-host-validation"])
        self.assertNotIn("T81", tasks["subscription-benchmark"])
        self.assertIn("T39", qualify.TASKS["live-host-validation"])
        for group in checks:
            data = json.loads(self.summary(group, "supervised"))
            data.update(profile="available-hosts", hosts=["agy", "codex"],
                        artifacts={key: hashlib.sha256(key.encode()).hexdigest() for key in tasks[group]})
            if group == "subscription-benchmark":
                data["decision"] = "MEASURED"
            summary = evidence.canonical(data)
            envelope = self.receipt(group, summary, mode="supervised", profile="available-hosts",
                                    hosts=["agy", "codex"], tasks=tasks[group],
                                    checks=dict.fromkeys(checks[group], True))
            with self.assertRaises(ValueError):
                self.ledger.record(envelope, summary)
            with self.assertRaises(ValueError):
                ledger.record(envelope.replace(b'"agy"', b'"other"'), summary)
            ledger.record(envelope, summary)
        self.assertEqual(set(ledger.read()), set(checks))
