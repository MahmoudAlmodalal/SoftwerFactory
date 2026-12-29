"""Coordinator-only authorization. The host authenticates actors and fixes store paths."""

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


def _reference(*parts):
    if not all(isinstance(p, str) and p.strip() for p in parts):
        raise ValueError("Expected nonempty scope strings")
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        path.is_symlink()
        or path.stat().st_uid != os.geteuid()
        or path.stat().st_mode & 0o077
    ):
        raise ValueError("Coordinator directory must be private")


def project_vault(store, project):
    """Locate a project without creating its vault or opening its database."""
    stat = project.stat()
    return Path(store) / _reference(str(project), str(stat.st_dev), str(stat.st_ino))


class Policy:
    def __init__(self, store, project):
        project = Path(project).resolve(strict=True)
        root = Path(store)
        if (
            not project.is_dir()
            or not root.is_absolute()
            or root != root.resolve()
            or root.is_relative_to(project)
        ):
            raise ValueError("Use a fixed external coordinator directory")
        _private(root)
        self.vault = project_vault(root, project)
        _private(self.vault)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS config(owner TEXT, version TEXT);
                CREATE TABLE IF NOT EXISTS grants(scope TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS audit(
                    timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
                    event TEXT, reference TEXT, reason TEXT
                );
            """)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.vault / "policy.db")
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def _log(db, event, reference, reason):
        db.execute(
            "INSERT INTO audit(event,reference,reason) VALUES(?,?,?)",
            (event, reference, reason),
        )

    def configure(self, owner, version):
        reference = _reference(owner, version)
        with self._connect() as db:
            if db.execute("SELECT * FROM config").fetchone() != (owner, version):
                db.execute("DELETE FROM grants")
                db.execute("DELETE FROM config")
                db.execute("INSERT INTO config VALUES(?,?)", (owner, version))
                self._log(db, "configure", reference, "grants cleared")

    def _decide(self, event, actor, operation, target, revision):
        with self._connect() as db:
            cfg = db.execute("SELECT * FROM config").fetchone()
            scope = _reference(actor, operation, target, revision, *(cfg or ()))
            if not cfg:
                reason = "policy missing"
            elif cfg[0] != actor:
                reason = "unauthorized actor"
            elif event == "approve":
                db.execute("INSERT OR IGNORE INTO grants VALUES(?)", (scope,))
                reason = "approved"
            elif event == "revoke":
                db.execute("DELETE FROM grants WHERE scope=?", (scope,))
                reason = "revoked"
            elif db.execute("SELECT 1 FROM grants WHERE scope=?", (scope,)).fetchone():
                reason = "approved"
            else:
                reason = "exact approval required"
            self._log(db, event, scope, reason)
        if event in ("approve", "revoke") and reason not in ("approved", "revoked"):
            raise PermissionError(reason)
        return {"allowed": reason == "approved", "reference": scope, "reason": reason}

    def approve(self, actor, operation, target, revision):
        return self._decide("approve", actor, operation, target, revision)

    def revoke(self, actor, operation, target, revision):
        return self._decide("revoke", actor, operation, target, revision)

    def request(self, actor, operation, target, revision, source="plan"):
        event = source if source in ("plan", "skill", "retry") else "request"
        return self._decide(event, actor, operation, target, revision)

    def record(self, kind, status):
        if kind not in ("worker", "migration", "restore", "check") or status not in (
            "passed",
            "failed",
            "timeout",
            "blocked",
        ):
            raise ValueError("Expected a redacted outcome")
        reference = os.urandom(16).hex()
        with self._connect() as db:
            self._log(db, kind, reference, status)
        return reference

    def audit(self):
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            return [
                dict(row) for row in db.execute("SELECT * FROM audit ORDER BY rowid")
            ]
