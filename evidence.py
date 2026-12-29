"""Offline, dual-signed qualification receipts. The coordinator owns this directory."""

import hashlib
import json
import os
import pwd
import re
import sqlite3
import stat
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def location():
    # Do not accept a project-supplied HOME, path or keyring from command arguments.
    return Path(pwd.getpwuid(os.geteuid()).pw_dir) / ".agentc-qualification"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def decode(raw):
    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError("Duplicate field")
        return dict(items)
    return json.loads(raw, object_pairs_hook=unique)


def _private(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077 or (not directory and info.st_nlink != 1)):
        raise PermissionError("Unsafe registry permissions")


def _verify(envelope, keys, digest, commit, requirements, tasks, profile="original"):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if set(envelope) != {"result", "author", "reviewer"}:
        raise ValueError("Unexpected receipt")
    result = envelope["result"]
    group = result["requirement"]
    fields = {"schema", "mode", "digest", "commit", "requirement", "tested_at",
              "author", "reviewer", "checks", "tasks", "report_sha256"}
    if profile == "available-hosts":
        fields.update(("profile", "hosts"))
        if result["profile"] != profile or result["hosts"] != ["agy", "codex"]:
            raise ValueError("Wrong host profile")
    if (set(result) != fields
            or result["schema"] != "agentc.evidence.v1"
            or result["mode"] != ("live" if profile == "original" else "supervised")
            or group not in requirements or result["digest"] != digest
            or result["commit"] != commit or not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", commit)
            or not re.fullmatch("[a-f0-9]{64}", digest)
            or not re.fullmatch("[a-f0-9]{64}", result["report_sha256"])
            or result["author"] == result["reviewer"]
            or not isinstance(result["checks"], dict)
            or set(result["checks"]) != set(requirements[group])
            or not all(value is True for value in result["checks"].values())
            or result["tasks"] != tasks[group]):
        raise ValueError("Incomplete or mismatched evidence")
    if group == "protected-self-update" and result["reviewer"] != keys.get("owner"):
        raise PermissionError("Protected updates require the designated owner")
    date = datetime.strptime(result["tested_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if date > datetime.now(timezone.utc):
        raise ValueError("Future evidence")
    public = set()
    for role in ("author", "reviewer"):
        identity = result[role]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,95}", identity):
            raise ValueError("Invalid principal")
        key = bytes.fromhex(keys[role][identity])
        if key in public:
            raise PermissionError("Shared key")
        public.add(key)
        try:
            Ed25519PublicKey.from_public_bytes(key).verify(
                bytes.fromhex(envelope[role]), canonical(result))
        except InvalidSignature as exc:
            raise PermissionError("Signature rejected") from exc
    return result


def _report(raw, result):
    if not raw or hashlib.sha256(raw).hexdigest() != result["report_sha256"]:
        raise ValueError("Report mismatched")
    report = decode(raw)
    expected = {k: result[k] for k in ("mode", "commit", "digest", "requirement", "tested_at")}
    expected["decision"] = "ADVANCE" if result["requirement"] == "subscription-benchmark" else "PASS"
    if result["mode"] == "supervised":
        expected.update(profile=result["profile"], hosts=result["hosts"])
        if result["requirement"] == "subscription-benchmark":
            expected["decision"] = "MEASURED"
    artifacts = report.pop("artifacts", None) if isinstance(report, dict) else None
    if (report != expected or not isinstance(artifacts, dict)
            or set(artifacts) != set(result["tasks"])
            or not all(re.fullmatch("[0-9a-f]{64}", value) for value in artifacts.values())):
        raise ValueError("Live acceptance report required")
    if len(set(artifacts.values())) != len(artifacts):
        raise ValueError("Repeated task evidence")
    return artifacts


class Registry:
    def __init__(self, root, digest, commit, requirements, tasks, *, profile="original"):
        if profile not in ("original", "available-hosts"):
            raise ValueError("Unsupported evidence profile")
        home = location()
        if (not home.is_absolute() or home.resolve() != home
                or home.is_relative_to(root.resolve())):
            raise PermissionError("Registry must be external")
        self.keyring = home / "keys.json"
        self._keys()
        self.db = home / ("receipts.sqlite" if profile == "original" else "available-hosts.sqlite")
        self.scope = digest, commit, requirements, tasks, profile

    def _keys(self):
        _private(self.keyring.parent, directory=True)
        _private(self.keyring)
        return decode(self.keyring.read_bytes())

    def record(self, raw, report):
        """The supplied report is hashed locally. Retain it separately under access control."""
        envelope = decode(raw)
        result = _verify(envelope, self._keys(), *self.scope)
        artifacts = _report(report, result)
        try:
            os.close(os.open(self.db, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
        _private(self.db)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS evidence (
                digest TEXT, revision TEXT, requirement TEXT, report TEXT UNIQUE,
                envelope BLOB, summary BLOB, PRIMARY KEY(digest, revision, requirement))""")
            db.execute("""CREATE TABLE IF NOT EXISTS artifacts (
                hash TEXT PRIMARY KEY, report TEXT, task TEXT, UNIQUE(report,task))""")
            db.executemany("INSERT INTO artifacts VALUES(?,?,?)",
                           [(digest, result["report_sha256"], task)
                            for task, digest in artifacts.items()])
            db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?)", (
                result["digest"], result["commit"], result["requirement"],
                result["report_sha256"], canonical(envelope), report))
        return result["requirement"]

    def read(self):
        keys = self._keys()
        _private(self.db)
        results = {}
        reports = set()
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as db:
            for group, report, raw, summary in db.execute(
                "SELECT requirement,report,envelope,summary FROM evidence WHERE digest=? AND revision=?",
                self.scope[:2],
            ):
                result = _verify(decode(raw), keys, *self.scope)
                pinned = dict(db.execute("SELECT task,hash FROM artifacts WHERE report=?", (report,)))
                if pinned != _report(summary, result):
                    raise ValueError("Task evidence changed")
                if (group != result["requirement"] or report != result["report_sha256"]
                        or group in results or report in reports):
                    raise ValueError("Conflicting evidence")
                results[group] = result
                reports.add(report)
        return results
