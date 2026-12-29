"""Execution consent is an additional gate. Only the coordinator may call this module."""

import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from stat import S_ISREG

MODES = ("auto", "first", "each", "deny")
OP = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*")


def validate(rules):
    if not isinstance(rules, dict) or any(
        (key != "*" and not OP.fullmatch(key)) or mode not in MODES
        for key, mode in rules.items()
    ):
        raise ValueError("Invalid execution permissions")


def _operations(operation, target, effects):
    if not OP.fullmatch(operation) or not isinstance(target, str) or not target.strip():
        raise ValueError("Invalid operation or target")
    yield operation
    for item in effects:
        yield from _operations(
            item["operation"], item["target"], item.get("effects", [])
        )


def _mode(rules, operation, default="auto"):
    return max(
        (
            v
            for k, v in rules.items()
            if k == "*" or operation == k or operation.startswith(k + ".")
        ),
        key=MODES.index,
        default=default,
    )


@contextmanager
def _store(root, home):
    root = root.resolve(strict=True)
    info = root.stat()
    key = json.dumps([str(root), info.st_dev, info.st_ino])
    folder = home / ".agentc-permissions"
    if (
        folder.resolve() != folder
        or folder.is_relative_to(root)
        or root.is_relative_to(folder)
    ):
        raise ValueError("Use private unlinked storage outside the project")
    for path in (home, folder):
        path.mkdir(mode=0o700, exist_ok=True)
        stat = path.stat()
        if stat.st_uid != os.geteuid() or stat.st_mode & (
            0o077 if path == folder else 0o022
        ):
            raise ValueError("Permission storage must be owner controlled")
    file = folder / "studio.db"
    for path in folder.glob("studio.db*"):
        try:
            info = path.lstat()
        except FileNotFoundError:  # Another request just removed its journal
            continue
        if (
            not S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.geteuid()
        ):
            raise ValueError("Refusing linked or foreign permission storage")
    file.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(file)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS projects (project TEXT PRIMARY KEY, entries TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS history(project TEXT, at REAL, event TEXT, operation TEXT, id TEXT, duration TEXT)"
        )
        row = db.execute(
            "SELECT entries FROM projects WHERE project=?", (key,)
        ).fetchone()
        entries = json.loads(row[0]) if row else {}
        now = time.time()

        def log(event, entry):
            db.execute(
                "INSERT INTO history VALUES(?,?,?,?,?,?)",
                (
                    key,
                    now,
                    event,
                    entry["operation"],
                    entry["id"],
                    entry.get("duration"),
                ),
            )

        for entry in list(entries.values()):
            if entry.get("expires") and entry["expires"] <= now:
                log("expired", entry)
                del entries[entry["id"]]
        row_rules = db.execute(
            "SELECT entries FROM projects WHERE project='global'"
        ).fetchone()
        global_rules = json.loads(row_rules[0]) if row_rules else {}
        yield db, key, entries, now, log, global_rules
        if not row or json.loads(row[0]) != entries:
            db.execute(
                "INSERT OR REPLACE INTO projects VALUES(?,?)",
                (key, json.dumps(entries)),
            )


def request(root, home, action, data):
    """Owner API. No untrusted project metadata can create an approval."""
    with _store(root, home) as (db, key, entries, now, log, global_rules):
        if action == "permission.policy":
            validate(data["rules"])
            if global_rules != data["rules"]:
                global_rules = data["rules"]
                db.execute("DELETE FROM projects")
                entries.clear()
                db.execute(
                    "INSERT INTO projects VALUES('global',?)",
                    (json.dumps(global_rules),),
                )
                log("policy", {"operation": "*", "id": ""})
        elif action == "permission.deny":
            entry = entries.get(data["id"])
            if not entry or entry["state"] != "pending":
                raise ValueError("Unknown pending request")
            entry.update(state="denied")
            log("denied", entry)
        elif action == "permission.approve":
            entry = entries.get(data.get("id"))
            duration = data.get("duration")
            if (
                not entry
                or entry["state"] != "pending"
                or duration not in ("once", "run", "ttl", "persistent")
                or (entry["mode"] == "each" and duration != "once")
            ):
                raise ValueError("Invalid approval")
            if duration == "ttl":
                seconds = data.get("seconds")
                if type(seconds) is not int or not 1 <= seconds <= 31536000:
                    raise ValueError("Duration must be 1–31536000 seconds")
                entry["expires"] = now + seconds
            entry.update(state="active", duration=duration)
            log("approved", entry)
        elif action == "permission.revoke":
            entry = entries.pop(data["id"])
            log("revoked", entry)
        elif action != "permission.status":
            raise ValueError("Unknown permission action")
        db.row_factory = sqlite3.Row
        audit = db.execute(
            "SELECT at,event,operation,id,duration FROM history WHERE project=? ORDER BY rowid DESC LIMIT 200",
            (key,),
        )
        return {
            "rules": global_rules,
            "active": [e for e in entries.values() if e["state"] != "pending"],
            "pending": [e for e in entries.values() if e["state"] == "pending"],
            "audit": [dict(row) for row in audit],
        }


def authorize(
    root,
    home,
    *,
    operation,
    target,
    revision,
    run,
    project=None,
    agent=None,
    stage=None,
    element=None,
    effects=()
):
    if not all(isinstance(v, str) and v.strip() for v in (revision, run)):
        raise ValueError("Expected immutable revision and run ID")
    scopes = [r for r in (project, agent, stage, element) if r is not None]
    for rules in scopes:
        validate(rules)
    binding = {
        "operation": operation,
        "target": target,
        "revision": revision,
        "effects": json.loads(json.dumps(effects)),
    }
    with _store(root, home) as (_db, _key, entries, now, log, global_rules):
        operations = list(_operations(operation, target, binding["effects"]))
        modes = [_mode(global_rules, op, "first") for op in operations]
        mode = max(
            modes + [_mode(rules, op) for op in operations for rules in scopes],
            key=MODES.index,
        )

        def decision(reason, entry):
            return {
                "allowed": reason == "approved",
                "mode": mode,
                "id": entry["id"],
                "reason": reason,
            }

        if mode == "deny":
            denied = {"id": "", "operation": operation}
            log("blocked", denied)
            return decision("denied", denied)
        for entry in sorted(
            entries.values(),
            key=lambda e: ("denied", "active", "pending").index(e["state"]),
        ):
            if any(entry[k] != v for k, v in binding.items()):
                continue
            if entry["run"] != run and entry.get("duration") not in (
                "ttl",
                "persistent",
            ):
                continue
            if entry["state"] == "denied":
                return decision("denied", entry)
            if entry["mode"] != mode:
                continue
            if entry["state"] == "active":
                if entry["duration"] == "once":
                    log("consumed", entry)
                    del entries[entry["id"]]
                else:
                    log("used", entry)
                return decision("approved", entry)
            return decision("pending", entry)
        if mode == "auto":
            automatic = {"id": "", "operation": operation}
            log("automatic", automatic)
            return decision("approved", automatic)
        entry = dict(
            **binding,
            id=secrets.token_hex(16),
            mode=mode,
            run=run,
            state="pending",
            at=now
        )
        entries[entry["id"]] = entry
        log("requested", entry)
        return decision("pending", entry)
