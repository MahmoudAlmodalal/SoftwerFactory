"""Studio owner operations on the external connector registry. Never dispatch here."""

import fcntl
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import managers
from customize import check
from design_gate import fingerprint


def _name(value):
    return isinstance(value, str) and re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value
    )


def _in_project(path, root):
    return Path(os.path.abspath(path)).is_relative_to(
        root
    ) or path.resolve().is_relative_to(root)


def _servers(root, home):
    # Validate before managers reads either settings file. Never pass a project.
    try:
        for path in (
            home,
            home / ".claude.json",
            home / ".codex",
            home / ".codex/config.toml",
        ):
            _trusted(path, root)
        configs, errors = managers.servers(home)
    except (OSError, ValueError, RuntimeError):
        return {}
    if errors:
        return {}
    servers = {}
    for name, (path, row) in configs.items():
        if (
            not _name(name)
            or row.get("disabled")
            or row.get("enabled") is False
            or row.get("type", "stdio") != "stdio"
        ):
            continue
        if set(row) - {"command", "args", "type", "enabled", "disabled"}:
            continue
        cmd, args = row.get("command"), row.get("args", [])
        if (
            not isinstance(cmd, str)
            or not isinstance(args, list)
            or not all(isinstance(s, str) and "\0" not in s for s in [cmd, *args])
        ):
            continue
        try:
            if (
                not Path(cmd).is_absolute()
                or not Path(cmd).is_file()
                or not os.access(cmd, os.X_OK)
            ):
                continue
            if _in_project(Path(cmd), root) or any(
                _in_project(
                    home / (s.split("=", 1)[-1] if s.startswith("-") else s), root
                )
                for s in args
            ):
                continue
            pin = fingerprint([str(path), row, str(Path(cmd).resolve())])
        except (OSError, RuntimeError, ValueError):
            continue
        servers[name] = (pin, [cmd, *args])
    return servers


def resolve_mcp(root, home, entry):
    """Recheck the operator settings at approval and again at dispatch."""
    pin, argv = _servers(root, home).get(entry.get("server"), (None, None))
    check(pin and pin == entry.get("server_pin"), "MCP settings changed or unavailable")
    return {**entry, "argv": argv}


def _entry(root, servers, entry):
    check(isinstance(entry, dict), "Expected connector")
    if entry.get("kind") == "api":
        msg = "Expected a fixed HTTPS endpoint without credentials, query or fragment"
        check(
            set(entry) == {"kind", "url", "method"}
            and entry["method"] in ("GET", "POST")
            and isinstance(entry["url"], str),
            msg,
        )
        url = entry["url"]
        check(
            re.fullmatch(
                r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9._~/-]*)?", url
            ),
            msg,
        )
        parsed = urlsplit(url)
        check(parsed.hostname and parsed.port != 0, msg)
        return entry
    if entry.get("kind") == "mcp":
        check(
            set(entry) == {"kind", "server", "tool"}
            and _name(entry["server"])
            and _name(entry["tool"])
            and entry["server"] in servers,
            "Expected configured local MCP server and fixed tool",
        )
        return {**entry, "server_pin": servers[entry["server"]][0]}
    if entry.get("kind") == "cli":
        argv = entry.get("argv")
        check(
            set(entry) == {"kind", "argv"}
            and isinstance(argv, list)
            and argv
            and all(isinstance(a, str) and "\0" not in a for a in argv),
            "Expected fixed command",
        )
        cmd = Path(argv[0])
        check(
            not any(
                re.search(r"(?i)token|secret|pass(word|wd)?|api[-_]?key|bearer|://", a)
                for a in argv[1:]
            ),
            "Do not include credentials in arguments",
        )
        check(
            cmd.is_absolute()
            and cmd.parent in (Path("/bin"), Path("/usr/bin"))
            and cmd.resolve().is_relative_to("/usr/bin")
            and not _in_project(cmd, root)
            and cmd.is_file()
            and os.access(cmd, os.X_OK),
            "Expected isolated system executable",
        )
        return entry
    raise ValueError("Unknown connector type")


def _save(path, rows):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        staged = Path(out.name)
    try:
        staged.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def _pin(entry, servers):
    if isinstance(entry, dict) and entry.get("kind") == "mcp" and "server" in entry:
        server = entry["server"]
        pin, argv = servers.get(server, (None, None)) if _name(server) else (None, None)
        return (
            fingerprint({**entry, "argv": argv})
            if pin and pin == entry.get("server_pin")
            else None
        )
    return fingerprint(entry)


def _library(rows, servers):
    return {
        "servers": sorted(servers),
        "connectors": [
            {"name": name, "kind": entry["kind"], "pin": _pin(entry, servers)}
            for name, entry in sorted(rows.items())
            if _name(name)
            and isinstance(entry, dict)
            and entry.get("kind") in ("api", "cli", "mcp")
        ],
    }


def _trusted(path, root):
    check(
        path.resolve() == path and not path.is_relative_to(root),
        "Expected operator path outside project",
    )
    if path.exists():
        info = path.stat()
        check(
            info.st_uid == os.getuid() and not info.st_mode & 0o022,
            "Unsafe operator file permissions",
        )
        check(
            path.is_dir() or (path.is_file() and info.st_nlink == 1),
            "Unsafe operator file type",
        )


def request(root, home, action, data):
    root = root.resolve()
    _trusted(home, root)
    # Serialize Studio updates across projects, including first-time creation.
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return _locked(root, home, action, data)
    finally:
        os.close(fd)


def _locked(root, home, action, data):
    path = home / ".config/agentc/connectors.json"
    for part in (home / ".config", path.parent, path):
        _trusted(part, root)
    check(not path.exists() or path.is_file(), "Expected connector registry file")
    raw = path.read_bytes() if path.exists() else None
    rows = json.loads(raw) if raw is not None else {}
    check(isinstance(rows, dict), "Invalid connector registry")
    servers = _servers(root, home)
    if action == "connectors.list":
        return _library(rows, servers)
    name, op = data.get("name"), data.get("op")
    check(
        _name(name) and op in ("create", "edit", "delete"),
        "Expected connector name and operation",
    )
    check(
        (op == "create") == (name not in rows), "Connector already exists or is missing"
    )
    before = _pin(rows[name], servers) if name in rows else None
    if op == "delete":
        check("entry" not in data, "Unexpected replacement")
        del rows[name]
        entry = None
    else:
        entry = rows[name] = _entry(root, servers, data.get("entry"))
    digest = fingerprint(
        [
            str(path),
            str(root),
            None if raw is None else hashlib.sha256(raw).hexdigest(),
            op,
            name,
            entry,
        ]
    )
    if action == "connectors.preview":
        return {
            "digest": digest,
            "before": before,
            "pin": _pin(entry, servers) if entry else None,
        }
    check(
        action == "connectors.confirm" and data.get("digest") == digest,
        "Review the current preview",
    )
    (home / ".config").mkdir(mode=0o700, exist_ok=True)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    check(
        (path.read_bytes() if path.exists() else None) == raw,
        "Review the current preview",
    )
    _save(path, rows)
    return _library(rows, servers)
