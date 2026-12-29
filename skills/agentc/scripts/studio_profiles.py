"""Operator library and deterministic resolution of project-pinned profiles."""

import json
import os
import re
import sqlite3
from contextlib import closing
from stat import S_ISREG

import model_catalog
import studio_permissions
import workflow
from customize import ID, check, keys, overlay_agent, strings

KINDS = ("agents", "prompts", "teams", "elements")

AGENT_FIELDS = {
    "role",
    "host",
    "model",
    "paths",
    "skills",
    "tokens",
    "prompt",
    "promptId",
    "variables",
    "fallback",
    "permissions",
}


def _render(template, variables):
    check(isinstance(template, str), "Invalid prompt")
    remaining = 131072

    def replace(match):
        nonlocal remaining
        name = match[1]
        value = variables.get(name)
        check(isinstance(value, str), f"Missing prompt variable {name}")
        remaining -= len(value)
        check(remaining >= 0, "Prompt too large")
        return value

    return re.sub(r"\{\{\s*([\w-]+)\s*\}\}", replace, template)


def resolve(config, node):
    """Resolve local snapshots only. A shared-library edit cannot change a run."""
    if node.get("kind") not in ("agent", "review"):
        return dict(node)
    layers = []
    key = node.get("agent")
    if key:
        _identifier(key)
        agent = config.get("agents", {}).get(key)
        check(isinstance(agent, dict), f"Unknown agent {key}")
        layers = [agent, config.get("agentOverrides", {}).get(key, {})]
    result = {}
    rules = {}
    variables = {}
    for layer in [*layers, node]:
        _agent_fields(layer, key)
        if layer.get("prompt"):
            result.pop("promptId", None)
        if layer.get("promptId"):
            result.pop("prompt", None)
        variables.update(layer.get("variables", {}))
        if layer is node:
            result = overlay_agent(result, node)
            perms = node.get("agentPermissions", {})
        else:
            result = overlay_agent(
                result,
                {k: layer[k] for k in AGENT_FIELDS - {"permissions"} if k in layer},
            )
            perms = layer.get("permissions", {})
        studio_permissions.validate(perms)
        for op, mode in perms.items():
            rules[op] = max(
                rules.get(op, "auto"), mode, key=studio_permissions.MODES.index
            )
    if rules:
        result["agentPermissions"] = rules
    if result.get("promptId"):
        key = result["promptId"]
        prompt = config.get("prompts", {}).get(key)
        check(
            isinstance(prompt, dict) and prompt.get("prompt"), f"Unknown prompt {key}"
        )
        result["prompt"] = prompt["prompt"]
    if "prompt" in result and node.get("literalPrompt") is not True:
        result["prompt"] = _render(result["prompt"], variables)
    if variables:
        result["variables"] = variables
    return result


def _store(root, home):
    folder = home / ".agentc-profiles"
    root = root.resolve(strict=True)
    check(
        folder.resolve() == folder
        and not folder.is_relative_to(root)
        and not root.is_relative_to(folder),
        "Use an unlinked profile library outside the project",
    )
    for path in (home, folder):
        path.mkdir(mode=0o700, exist_ok=True)
        info = path.stat()
        check(
            info.st_uid == os.geteuid()
            and not info.st_mode & (0o077 if path == folder else 0o022),
            "Expected operator-owned profile storage",
        )
    for path in folder.glob("library.db*"):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        check(
            S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == os.geteuid(),
            "Refusing linked or foreign library files",
        )
    return sqlite3.connect(folder / "library.db")


def _identifier(key):
    check(
        isinstance(key, str) and ID.fullmatch(key) and key != "constructor",
        "Invalid profile ID",
    )
    return key


def _agent_fields(value, key):
    check(isinstance(value, dict), "Invalid agent profile")
    for k in ("role", "host", "model", "prompt"):
        check(isinstance(value.get(k, ""), str), f"Invalid {k}")
    if value.get("promptId"):
        _identifier(value["promptId"])
    for k in ("skills", "paths", "fallback"):
        check(strings(value.get(k, [])), f"Invalid {k}")
    for other in value.get("fallback", []):
        check(_identifier(other) != key, "Cannot fall back to self")
    variables = value.get("variables", {})
    check(
        isinstance(variables, dict)
        and all(isinstance(v, str) for v in variables.values()),
        "Invalid variables",
    )
    tokens = value.get("tokens", 0)
    check(type(tokens) is int and tokens >= 0, "Invalid tokens")


def _validate(kind, value):
    check(isinstance(value, dict), "Invalid profile")
    key = _identifier(value.get("id"))
    check(strings([value.get("title")]), "Expected profile title")
    fields = {"id", "title"}
    if kind == "agents":
        keys(value, fields | AGENT_FIELDS)
        _agent_fields(value, key)
    elif kind == "prompts":
        keys(value, fields | {"prompt"})
        check(strings([value.get("prompt")]), "Expected prompt text")
    elif kind == "teams":
        keys(value, fields | {"agents"})
        members = value.get("agents")
        check(
            strings(members) and members and len(set(members)) == len(members),
            "Expected distinct agents",
        )
        for member in members:
            _identifier(member)
    else:
        for node in workflow.compile_graph({"nodes": [value]})["nodes"]:
            if node.get("agent"):
                _identifier(node["agent"])
            _agent_fields(node, node.get("agent"))
    for k in ("permissions", "agentPermissions", "elementPermissions"):
        studio_permissions.validate(value.get(k, {}))
    return key


def _load(db, kind, key, version=None):
    _identifier(key)
    check(
        version is None or (type(version) is int and 0 < version < 2**63),
        "Invalid profile version",
    )
    row = db.execute(
        "SELECT version,value FROM profiles WHERE kind=? AND id=? "
        "AND (? IS NULL OR version=?) ORDER BY version DESC LIMIT 1",
        (kind, key, version, version),
    ).fetchone()
    check(row, f"Unknown {kind} version for {key}")
    return row[0], json.loads(row[1])


def _pin(db, kind, key, version):
    """Resolve dependencies once, for review before copying into the project."""
    result = {}
    pending = [(kind, key, version)]
    while pending:
        kind, key, version = pending.pop()
        section = result.setdefault(kind, {})
        if key in section:
            continue
        revision, value = _load(db, kind, key, version)
        section[key] = dict(value, version=revision)
        if kind == "teams":
            pending.extend(("agents", x, None) for x in value["agents"])
        elif kind in ("agents", "elements"):
            nodes = (
                [value]
                if kind == "agents"
                else workflow.compile_graph({"nodes": [value]})["nodes"]
            )
            for node in nodes:
                pending.extend(("agents", x, None) for x in node.get("fallback", []))
                if node.get("agent"):
                    pending.append(("agents", node["agent"], None))
                if node.get("promptId"):
                    pending.append(("prompts", node["promptId"], None))
    return {"profiles": result}


def request(root, home, action, data):
    """Append-only revisions. Cross-project writes serialize in the operator store."""
    with closing(_store(root, home)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS profiles (kind TEXT, id TEXT, version INTEGER, "
            "title TEXT, value TEXT, PRIMARY KEY(kind,id,version))"
        )
        if action == "profile.list":
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT kind,id,version,title FROM profiles ORDER BY kind,id,version DESC"
            )
            return {"items": [dict(row) for row in rows]}
        if action == "profile.import":
            data = data["bundle"]
            keys(data, {"kind", "value", "schema"})
            check(
                type(data.get("schema")) is int and data["schema"] == 1,
                "Unknown profile schema",
            )
            action = "profile.save"
        kind = data.get("kind")
        check(kind in KINDS, "Invalid profile type")
        if action == "profile.save":
            value = data["value"]
            key = _validate(kind, value)
            if kind == "agents" and (value.get("host") or value.get("model")):
                model_catalog.validate_model(
                    value.get("host"), value.get("model") or None, home
                )
        else:
            check(
                action
                in ("profile.get", "profile.restore", "profile.export", "profile.pin"),
                "Unknown profile action",
            )
            key = _identifier(data["id"])
            version = data.get("version")
            if action == "profile.pin":
                return _pin(db, kind, key, version)
            check(version is not None or action != "profile.restore", "Missing version")
            version, value = _load(db, kind, key, version)
            if action == "profile.export":
                return {"schema": 1, "kind": kind, "value": value}
            if action == "profile.get":
                return {"kind": kind, "id": key, "version": version, "value": value}
        version = db.execute(
            "SELECT COALESCE(MAX(version),0)+1 FROM profiles WHERE kind=? AND id=?",
            (kind, key),
        ).fetchone()[0]
        db.execute(
            "INSERT INTO profiles VALUES(?,?,?,?,?)",
            (kind, key, version, value["title"], json.dumps(value, allow_nan=False)),
        )
        return {"kind": kind, "id": key, "version": version, "value": value}
