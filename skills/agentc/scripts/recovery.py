"""Disposable migration rehearsal for synthetic items and approved cold SQLite snapshots."""

import hashlib
import json
import os
import re
import stat
from contextlib import closing
import sqlite3
import tempfile
from pathlib import Path


def _trial(sql, approved, irreversible):
    db = sqlite3.connect(":memory:")
    db.executescript(
        "CREATE TABLE items(id INTEGER PRIMARY KEY); INSERT INTO items VALUES(1),(2);"
    )
    snapshot = list(db.iterdump())
    backup = sqlite3.connect(":memory:")
    db.backup(backup)

    def restore():
        db.set_authorizer(lambda *_: sqlite3.SQLITE_OK)
        db.rollback()
        backup.backup(db)
        return list(db.iterdump()) == snapshot and db.execute(
            "PRAGMA integrity_check"
        ).fetchone() == ("ok",)

    db.execute("DELETE FROM items")
    db.commit()
    report = {
        "backup_verified": restore(),
        "restored": False,
        "rows_before": 2,
        "rows_after": None,
        "status": "blocked",
    }
    if not report["backup_verified"] or (irreversible and not approved):
        return report

    try:
        _migrate(db, sql, approved, report)
    finally:
        report["restored"] = restore()
        if not report["restored"]:
            report["status"] = "failed"
    return report


def _migrate(db, sql, approved, report):
    protected = False

    def authorize(action, table, column, database, trigger):
        nonlocal protected
        if action in (
            sqlite3.SQLITE_ATTACH,
            sqlite3.SQLITE_DETACH,
            sqlite3.SQLITE_PRAGMA,
            sqlite3.SQLITE_CREATE_VTABLE,
            sqlite3.SQLITE_DROP_VTABLE,
        ):
            return sqlite3.SQLITE_DENY
        additive = action in (
            sqlite3.SQLITE_SELECT,
            sqlite3.SQLITE_READ,
            sqlite3.SQLITE_CREATE_TABLE,
            sqlite3.SQLITE_TRANSACTION,
            sqlite3.SQLITE_FUNCTION,
        )
        schema_write = (
            action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE)
            and table == "sqlite_master"
        )
        if not approved and not additive and not schema_write:
            protected = True
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    db.set_authorizer(authorize)
    try:
        db.executescript(sql)
        db.commit()
        db.set_authorizer(lambda *_: sqlite3.SQLITE_OK)
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'"
        ).fetchone():
            report["rows_after"] = db.execute("SELECT count(*) FROM items").fetchone()[
                0
            ]
        report["status"] = "passed"
    except sqlite3.Error:
        report["status"] = "blocked" if protected else "failed"
    finally:
        db.set_authorizer(lambda *_: sqlite3.SQLITE_OK)


def rehearse(policy, actor, sql, irreversible=False):
    import isolation

    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("Expected migration SQL")
    target = "sqlite:items"
    revision = hashlib.sha256(sql.encode()).hexdigest()
    report = {"status": "failed", "backup_verified": False, "restored": False}
    with tempfile.TemporaryDirectory(dir=policy.vault) as temp:
        root = Path(temp)
        (root / "trial.py").write_text(Path(__file__).read_text())
        for approved in (False, True):
            (root / "input.json").write_text(json.dumps([sql, approved, irreversible]))
            result = isolation.run(
                root, ["/usr/bin/python3", "-I", "-S", "trial.py"], timeout=3
            )
            if result["status"] != "passed":
                report["status"] = result["status"]
                break
            report = json.loads((root / "result.json").read_text())
            if (
                report["status"] != "blocked"
                or not report["backup_verified"]
                or approved
            ):
                break
            decision = policy.request(actor, "migration", target, revision)
            if not decision["allowed"]:
                report["reason"] = decision["reason"]
                break
    report.update(
        target=target,
        revision=revision,
        reference=policy.record("migration", report["status"]),
    )
    return report


_MAX_DB = 16 << 20
_RECEIPT = ("reference", "revision", "snapshot_sha256", "rows_before", "rows_after")


def _capture(source, sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql.encode()) > 1 << 20:
        raise ValueError("Expected migration SQL of at most one MiB")
    path = Path(source).absolute()
    if path != path.resolve(strict=True) or not path.is_file():
        raise ValueError("Expected a regular cold snapshot")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        before = os.fstat(f.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                or not 0 < before.st_size <= _MAX_DB):
            raise ValueError("Unsafe or oversized snapshot")
        data = f.read(_MAX_DB + 1)
        after = path.stat()
        if (not os.path.samestat(before, after) or before.st_ctime_ns != after.st_ctime_ns
                or len(data) != before.st_size
                or any(os.path.lexists(str(path) + s) for s in ("-wal", "-shm", "-journal"))):
            raise ValueError("Expected a stable, checkpointed snapshot")
    checksum = hashlib.sha256(data).hexdigest()
    scope = json.dumps(["snapshot-v1", str(path), checksum, sql]).encode()
    return data, checksum, hashlib.sha256(scope).hexdigest()


def snapshot_scope(source, sql):
    """Owner reviews an exact source path, database image and migration."""
    _, _, revision = _capture(source, sql)
    return "sqlite:items", revision


def _snapshot_trial(sql, approved):
    report = dict(status="failed", rows_after=None)
    try:
        with closing(sqlite3.connect("trial.db")) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=ON")
            if sql is not None:
                _migrate(db, sql, approved, report)
                if report["status"] != "passed":
                    return report
            if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                    or db.execute("PRAGMA foreign_key_check").fetchone()
                    or not db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'"
                    ).fetchone()):
                report["status"] = "failed"
                return report
            report["rows_after"] = db.execute("SELECT count(*) FROM main.items").fetchone()[0]
            report["status"] = "passed"
    except (sqlite3.Error, ValueError):
        report["status"] = "failed"
    return report


def _isolated_copy(vault, backup, checksum, sql=None, approved=False):
    """SQL never sees the trusted backup. Each restore gets a fresh worker."""
    import isolation

    with tempfile.TemporaryDirectory(dir=vault) as temp:
        root = Path(temp)
        image = root / "trial.db"
        image.write_bytes(backup.read_bytes())
        if hashlib.sha256(image.read_bytes()).hexdigest() != checksum:
            return {"status": "failed"}
        (root / "trial.py").write_bytes(Path(__file__).read_bytes())
        (root / "input.json").write_text(json.dumps(dict(sql=sql, approved=approved)))
        result = isolation.run(root, ["/usr/bin/python3", "-I", "-S", "trial.py"], timeout=3)
        if result["status"] != "passed":
            return {"status": result["status"]}
        return json.loads((root / "result.json").read_text())


def rehearse_snapshot(policy, actor, source, sql):
    """Restore a byte-verified cold backup before and after migrating a separate copy."""
    data, checksum, revision = _capture(source, sql)
    target = "sqlite:items"
    report = dict(status="blocked", target=target, revision=revision, snapshot_sha256=checksum,
                  backup_verified=False, restored=False, rows_before=None, rows_after=None)
    grant = policy.request(actor, "rehearsal", target, revision)
    if grant["allowed"]:
        with tempfile.TemporaryDirectory(dir=policy.vault) as directory:
            backup = Path(directory) / "backup.db"
            backup.write_bytes(data)
            before = _isolated_copy(directory, backup, checksum)
            report["status"] = before["status"]
            if before["status"] == "passed":
                report.update(backup_verified=True, rows_before=before["rows_after"])
                extra = policy.request(actor, "migration", target, revision)
                try:
                    outcome = _isolated_copy(directory, backup, checksum, sql, extra["allowed"])
                    report.update(status=outcome["status"], rows_after=outcome.get("rows_after"))
                finally:
                    restored = _isolated_copy(directory, backup, checksum)
                    report["restored"] = restored == before
                    if not report["restored"]:
                        report["status"] = "failed"
    else:
        report["reason"] = grant["reason"]
    key = policy.record("migration", report["status"])
    report["reference"] = key
    if report["status"] == "passed":
        receipt = {k: report[k] for k in _RECEIPT}
        with (policy.vault / (key + ".recovery")).open("x") as output:
            json.dump(receipt, output)
    return report


def verify_receipt(policy, migration):
    """Verify only the redacted fields retained in the release bundle."""
    if not isinstance(migration, dict):
        return False
    key = migration.get("reference")
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
        return False
    path = policy.vault / (key + ".recovery")
    try:
        if path.is_symlink() or not path.is_file():
            return False
        expected = {k: migration[k] for k in _RECEIPT}
        return (all(type(expected[k]) is int for k in ("rows_before", "rows_after"))
                and json.loads(path.read_text()) == expected)
    except (OSError, ValueError, KeyError):
        return False


if __name__ == "__main__":
    payload = json.loads(Path("input.json").read_text())
    result = _snapshot_trial(**payload) if isinstance(payload, dict) else _trial(*payload)
    Path("result.json").write_text(json.dumps(result))
