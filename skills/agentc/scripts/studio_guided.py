"""Read-only guided task checks. No CLI, policy grants or dispatch from this API."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

import host_cli
import model_catalog
import studio_simulation
import subscription
from customize import check, settings
from guard import LocalGuard
from policy import project_vault
from subscription_runner import Host, _verify


EXCLUDED = {"node_modules", "vendor", "build", "dist", "target", "coverage",
            "__pycache__", "venv", "out", "generated", "bin", "obj"}
PRIVATE = re.compile(
    r"(^|[._-])(credentials?|secrets?|passwords?|tokens?|private|key|api[_-]?key|"
    r"id_rsa|id_ed25519|id_ecdsa|id_dsa|auth|keystore|env)([._-]|$)"
    r"|\.(pem|p12|pfx|jks|der|crt|sqlite3?|db|bak|pyc|log|exe|so|zip|tar|gz)$"
)
LIMIT = 500


def _allowed(path):
    return subscription.valid_path(path) and all(
        not part.startswith(".") and part not in EXCLUDED and not PRIVATE.search(part)
        for part in Path(path.casefold()).parts
    )


def _directory(root, directory):
    """Pin each component without following links, even during a concurrent rename."""
    check(directory == "" or _allowed(directory), "Invalid project directory")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        for part in Path(directory).parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except OSError:
        os.close(fd)
        raise


def _regular(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _files(root, directory):
    rows = []
    try:
        fd = _directory(root, directory)
        try:
            with os.scandir(fd) as children:
                for entry in children:
                    path = str(Path(directory) / entry.name)
                    if not _allowed(path):
                        continue
                    info = entry.stat(follow_symlinks=False)
                    folder = stat.S_ISDIR(info.st_mode)
                    if folder or _regular(info):
                        rows.append(dict(path=path, directory=folder))
                        if len(rows) > LIMIT:
                            break
        finally:
            os.close(fd)
    except OSError:
        raise ValueError("Invalid project directory") from None
    rows.sort(key=lambda row: (not row["directory"], row["path"].casefold()))
    return {"entries": rows[:LIMIT], "truncated": len(rows) > LIMIT}


def _selectable(root, path):
    if not _allowed(path):
        return False
    relative = Path(path)
    try:
        fd = _directory(root, str(relative.parent) if len(relative.parts) > 1 else "")
        try:
            return _regular(os.stat(relative.name, dir_fd=fd, follow_symlinks=False))
        finally:
            os.close(fd)
    except OSError:
        return False


def _environment(root, home, host, head):
    if not head or not (root / ".git").is_dir() or (root / ".git").is_symlink():
        return "git_required"
    if subscription.ambiguous_billing():
        return "ambiguous_billing"
    store = home / ".config/agentc/coordinator"
    vault = project_vault(store, root)
    try:
        for folder in (store, vault):
            check(folder.resolve() == folder and not folder.is_relative_to(root), "Unsafe directory")
            info = folder.stat()
            check(info.st_uid == os.geteuid() and not info.st_mode & 0o077, "Private directory required")
        if not (vault / "hosts.json").exists():
            return "coordinator_missing"
        config = host_cli._private_json(vault / "hosts.json")
        if host not in config["hosts"]:
            return "host_unconfigured"
        entry = config["hosts"][host]
        target = Host(**dict(entry, binary=Path(entry["binary"]), profile=Path(entry["profile"])))
        guard = config["guard"]
        LocalGuard(**guard)
        backend = Path(guard["executable"])
        paths = [target.binary, target.profile, backend]
        if guard.get("gateway_dir"):
            paths.append(Path(guard["gateway_dir"]))
        check(all(not p.is_relative_to(root) and p.resolve() == p for p in paths), "Invalid pins")
        _verify(target)
        check(backend.is_file() and os.access(backend, os.X_OK)
              and not backend.stat().st_mode & 0o022, "Guard not executable")
        digest = hashlib.sha256()
        with backend.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        check(digest.hexdigest() == guard["sha256"], "Guard pin changed")
    except FileNotFoundError:
        return "coordinator_missing"
    except (ValueError, OSError, KeyError, TypeError, RuntimeError):
        return "guard_invalid"
    return "ok"


def _check(root, home, doc):
    config = doc.get("studio", {})
    graph = config.get("workflow", {})
    nodes = graph.get("nodes", [])
    check(isinstance(nodes, list) and len(nodes) == 1 and isinstance(nodes[0], dict)
          and nodes[0].get("kind") == "agent", "Expected one agent task")
    node = nodes[0]
    host, model = node.get("host"), node.get("model") or None
    routing = {**settings(config)["routing"], **doc.get("routing", {})}
    rows = []

    def add(key, reason="ok", status=None):
        rows.append(dict(key=key, reason=reason,
                         status=status or ("ok" if reason == "ok" else "blocked")))

    known = isinstance(host, str) and host in subscription.COMMANDS
    eligible = (known and host in routing.get("allowed", subscription.COMMANDS)
                and host not in routing.get("unavailable", []))
    add("host", "host_disabled" if known and not eligible else
        "ok" if eligible and shutil.which(host) else "host_missing")
    try:
        model_catalog.validate_model(host, model, home)
        add("model")
    except ValueError:
        add("model", "model_unlisted" if model else "model_missing")
    add("login", "login_unverified", "unknown")
    paths = node.get("paths")
    if not paths:
        add("files", "files_missing")
    elif (not isinstance(paths, list) or not all(_selectable(root, p) for p in paths)
          or len(set(paths)) != len(paths)):
        add("files", "files_invalid")
    else:
        add("files")
    tokens = node.get("tokens")
    ceiling = routing.get("tokens")
    budget = graph.get("budget", ceiling)
    if not all(type(n) is int and n > 0 for n in (tokens, budget)):
        add("budget", "budget_missing")
    elif tokens > budget or (ceiling is not None and (type(ceiling) is not int or budget > ceiling)):
        add("budget", "budget_exceeded")
    else:
        add("budget")
    simulation, head = "", None
    try:
        result = studio_simulation.preview(root, home, doc)
        head = result["graph"]["head"]
        if not result["blockers"] and isinstance(node.get("prompt"), str) and node["prompt"].strip():
            simulation = result["simulation"]
    except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError):
        head = studio_simulation._head(root)
    add("workflow", "ok" if simulation else "workflow_invalid")
    add("environment", _environment(root, home, host, head))
    add("authorization", "approval_required", "pending")
    return dict(head=head, simulation=simulation, checks=rows,
                ready=not any(row["status"] == "blocked" for row in rows))


def request(root, home, action, data):
    if action == "guided.files":
        return _files(root, data.get("directory", ""))
    check(action == "guided.check", "Unknown guided action")
    return _check(root, home, data["doc"])
