"""Disposable migration rehearsal for the synthetic SQLite items fixture."""

import hashlib
import json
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
        report["restored"] = restore()
        if not report["restored"]:
            report["status"] = "failed"
    return report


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


if __name__ == "__main__":
    result = _trial(*json.loads(Path("input.json").read_text()))
    Path("result.json").write_text(json.dumps(result))
