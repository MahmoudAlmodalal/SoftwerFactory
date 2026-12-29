"""Offline provisioning for the local CLI. No project-supplied commands or tool calls."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import yaml

import agentc
import managers
import resolver
from customize import check

REGISTRY = ".config/agentc/factory-mcp.json"
MAX_CANDIDATES = 8


def _trusted(root, path, *, executable=False):
    check(path.is_absolute() and path.resolve() == path and not path.is_relative_to(root),
          "Expected an unlinked path outside the project")
    metadata = path.stat()
    owners = {0, os.getuid()} if executable else {os.getuid()}
    check(metadata.st_uid in owners and not metadata.st_mode & 0o022
          and stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1,
          "Unsafe file ownership or permissions")
    # Namespace mounts can map the root filesystem owner to an overflow UID.
    system_owner = Path("/").stat().st_uid
    for parent in path.parents:
        info = parent.stat()
        check(info.st_uid in {0, system_owner, os.getuid()}
              and (not info.st_mode & 0o022 or info.st_mode & stat.S_ISVTX),
              "Unsafe parent directory")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, "Repeated registry key")
        result[key] = value
    return result


def _registry(root, home):
    path = home / REGISTRY
    if not path.exists():
        return {}
    _trusted(root, path)
    check(path.stat().st_size <= 65536, "Oversized registry")
    data = json.loads(path.read_text(), object_pairs_hook=_unique)
    check(isinstance(data, dict) and set(data) == {"servers"} and isinstance(data["servers"], dict),
          "Expected a server registry")
    return data["servers"]


def _skills(root, home, info, apply):
    names = sorted(set(info.get("installable", [])))
    if not names:
        return []
    # Rebuild the proposal from the shipped catalog and recheck current policy.
    catalog = yaml.safe_load((agentc.ROOT / "catalog.yaml").read_text())["entries"]
    entries = {r["id"]: r for r in catalog if r["kind"] == "skill"
               and r["status"] not in ("missing", "rejected")}
    proposal = {"stack": "HTML, CSS, JavaScript", "alternatives": [], "gaps": [],
                "proposals": [entries[n] for n in names if n in entries]}
    current = resolver.resolve(proposal, root, home)
    matches = {item["id"]: item for item in current["matches"]}
    results = []
    for name in names:
        item = matches.get(name, {})
        status = item.get("status", "not-selected")
        if status == "eligible":
            status = item.get("installation", "installable")
            if apply and status == "installable":
                try:
                    resolver.install(proposal, root, home, [name])
                    status = "installed"
                except (ValueError, OSError, yaml.YAMLError):
                    status = "install-failed"
        results.append({"id": name, "status": status})
    return results


def _live(root, home, server):
    settings = managers._project_settings(home, root)
    for path in (settings, home / ".claude.json", home / ".codex/config.toml"):
        if path.exists() or path.is_symlink():
            _trusted(root, path)
    configs, errors = managers.servers(home, root)
    check(not errors, "Unreadable settings")
    canonical = managers.SERVERS.get(server, server)
    aliases = {key for key, name in managers.SERVERS.items() if name == canonical}
    for name in sorted(aliases | {server, canonical}):
        if name in configs:
            row = configs[name][1]
            return "disabled" if row.get("disabled") or row.get("enabled") is False else "configured"
    return None


def _save(root, home, server, command):
    """Publish only after the staged handshake, preserving the other project overrides."""
    path = managers._project_settings(home, root)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with agentc.project_lock(path.parent):
        check(_live(root, home, server) is None, "Settings changed")
        previous = path.read_bytes() if path.exists() else None
        data = json.loads(previous, object_pairs_hook=_unique) if previous else {"mcpServers": {}}
        check(isinstance(data.get("mcpServers"), dict) and server not in data["mcpServers"],
              "Settings changed")
        data["mcpServers"][server] = {"command": command, "env_vars": []}
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            temp.write_text(json.dumps(data))
            check((path.read_bytes() if path.exists() else None) == previous, "Settings changed")
            if previous is None:
                os.link(temp, path)
            else:
                temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def _attempt(root, home, server, row, index, apply):
    attempt = {"index": index, "status": "invalid-candidate"}
    if (not isinstance(row, dict) or set(row) - {"command", "sha256", "approval"}
            or not isinstance(row.get("command"), str)
            or not isinstance(row.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
        return attempt
    command = row["command"]
    spec = {"name": server, "command": command}
    try:
        _trusted(root, Path(command), executable=True)
        # A clean staging area keeps every approval scoped to a single named
        # server and avoids persisting a broken server in the user's settings.
        with tempfile.TemporaryDirectory(prefix="agentc-probe-") as tmp:
            stage = Path(tmp)
            preview = managers.setup_mcp(spec, root, stage)
            attempt["sha256"] = preview["executable_sha256"]
            if preview["executable_sha256"] != row["sha256"]:
                return dict(attempt, status="pin-mismatch")
            attempt["digest"] = preview["digest"]
            if row.get("approval") != preview["digest"]:
                return dict(attempt, status="approval-required")
            if not apply:
                return dict(attempt, status="approved")
            attempt["status"] = "unhealthy"
            result = managers.setup_mcp(spec, root, stage, approval=preview["digest"], timeout=4)
            if not result["connected"] or result["tool_count"] < 1:
                return attempt
            _trusted(root, Path(command), executable=True)
            check(hashlib.sha256(Path(command).read_bytes()).hexdigest() == row["sha256"],
                  "Local executable changed")
            _save(root, home, server, command)
            return dict(attempt, status="installed")
    except (OSError, ValueError, TypeError, RuntimeError):
        return attempt


def provision(root, home, info, *, apply=False):
    """Pass fresh output from factory_capabilities.select under the project lock."""
    check(type(apply) is bool, "Expected explicit apply flag")
    root = root.resolve(strict=True)
    home = home.resolve(strict=True)
    selected = {name for assignment in info["assignments"].values() for name in assignment["mcp"]}
    servers = []
    results = {"applied": apply, "skills": _skills(root, home, info, apply), "mcp": servers}
    if info["mode"] == "local" or not selected:
        return results
    registry = _registry(root, home)
    blocked = {d["id"]: d["status"] for d in info.get("diagnostics", [])
               if d["kind"] == "mcp" and d["status"] in ("disabled", "missing-credentials")}
    for server in sorted(selected):
        check(server in managers.SERVERS or server in managers.SERVERS.values(),
              "Unknown MCP server")
        report = {"server": server, "status": "unregistered", "attempts": []}
        servers.append(report)
        configured = blocked.get(server) or _live(root, home, server)
        if configured:
            report["status"] = configured
            continue
        rows = registry.get(server, [])
        check(isinstance(rows, list) and len(rows) <= MAX_CANDIDATES, "Invalid candidate list")
        for index, row in enumerate(rows):
            if apply and (_live(root, home, server) or _registry(root, home) != registry):
                report["status"] = "settings-changed"
                break
            attempt = _attempt(root, home, server, row, index, apply)
            report["attempts"].append(attempt)
            if report["status"] != "approved":
                report["status"] = attempt["status"]
            if attempt["status"] == "installed":
                break
    return results
