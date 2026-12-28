"""Local routing, redacted readiness and opt-in MCP stdio handshake."""

import json
import os
import selectors
import shutil
import subprocess
import time
from pathlib import Path

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

TOOLS = ("codex", "claude", "gemini", "opencode")
SERVERS = {
    "playwright-mcp": "playwright",
    "github-mcp-server": "github",
    "chrome-devtools-mcp": "chrome-devtools",
    "supabase-mcp": "supabase",
    "context7": "context7",
}


def team(plan, prefs):
    detected = [x for x in TOOLS if shutil.which(x)]
    allowed = prefs.get("allowed", list(TOOLS))
    if not isinstance(allowed, list) or any(x not in TOOLS for x in allowed):
        raise ValueError("Invalid routing allowlist")
    pool = [x for x in dict.fromkeys(allowed) if x in detected]
    roles = {"Planner", "Developer", "Reviewer"}
    roles.update(item["role"] for item in plan["proposals"])
    overrides = prefs.get("assign", {})
    if (
        not isinstance(overrides, dict)
        or set(overrides) - roles
        or any(x not in pool for x in overrides.values())
    ):
        raise ValueError("Unavailable tool or unknown role in assign")
    default = pool[0] if pool else None
    developer = overrides.get("Developer", default)
    other = next((x for x in pool if x != developer), developer)
    budget = prefs.get("tokens")
    if budget is not None and (type(budget) != int or budget < 1):
        raise ValueError("Token budget must be a positive integer")
    members = []
    for role in sorted(roles):
        review = "review" in role.lower()
        members.append(
            {
                "role": role,
                "tool": overrides.get(role, other if review else default),
                "session": "independent" if review else "isolated",
                "skills": [
                    x["id"]
                    for x in plan["proposals"]
                    if x["role"] == role and x["kind"] == "skill"
                ],
            }
        )
    return {
        "detected": detected,
        "roles": members,
        "token_limit": budget,
        "execution": "proposal-only",
    }


def servers(home):
    configs = {}
    errors = []
    for path, key, loader in [
        (home / ".claude.json", "mcpServers", json),
        (home / ".codex/config.toml", "mcp_servers", tomllib),
    ]:
        if not path.is_file():
            continue
        try:
            if loader is None:
                errors.append(path.name)
                continue
            rows = loader.loads(path.read_text()).get(key, {})
            for name, entry in rows.items():
                if isinstance(entry, dict):
                    configs[name] = (path, entry)
        except (ValueError, OSError, AttributeError):
            errors.append(path.name)
    return configs, errors


def integrations(plan, home):
    config, errors = servers(home)
    output = []
    for item in plan["proposals"]:
        if item["kind"] != "MCP":
            continue
        name = SERVERS.get(item["id"], item["id"])
        name = next((k for k in [name, item["id"]] if k in config), name)
        row = config.get(name, (None, {}))[1]
        status = "not-configured"
        if row:
            cmd = row.get("command")
            if row.get("enabled") is False or row.get("disabled") is True:
                status = "disabled"
            elif row.get("url"):
                status = "remote-unverified"
            elif isinstance(cmd, str) and cmd and shutil.which(cmd):
                status = "command-found"
            else:
                status = "missing-command"
        output.append(
            {"id": item["id"], "server": name, "status": status, "connected": False}
        )
    return {"servers": output, "unreadable": errors}


def probe(name, root, home, timeout=8):
    """Start one explicitly named user-configured local server. No tool calls."""
    config, _ = servers(home)
    if name not in config:
        raise ValueError("Not configured in user settings")
    path, row = config[name]
    cmd = row.get("command", "")
    exe = shutil.which(cmd)
    args = row.get("args", [])
    if (
        path.resolve().is_relative_to(root)
        or not exe
        or Path(exe).resolve().is_relative_to(root)
        or not isinstance(args, list)
        or not all(isinstance(s, str) for s in args)
        or row.get("enabled") is False
        or row.get("disabled")
        or row.get("url")
    ):
        raise ValueError(
            "Probe requires an enabled user-owned stdio server outside the project"
        )
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG") if k in os.environ}
    env.update(row.get("env", {}))
    with (
        subprocess.Popen(
            [exe, *args],
            cwd=home,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        ) as p,
        selectors.DefaultSelector() as poll,
    ):
        deadline = time.monotonic() + timeout
        poll.register(p.stdout, selectors.EVENT_READ)
        buf = b""

        def send(method, params, num=None):
            nonlocal buf
            msg = {"jsonrpc": "2.0", "method": method, "params": params}
            if num is not None:
                msg["id"] = num
            p.stdin.write((json.dumps(msg) + "\n").encode())
            p.stdin.flush()
            if num is None:
                return None
            while time.monotonic() < deadline:
                if b"\n" not in buf:
                    if not poll.select(max(0, deadline - time.monotonic())):
                        break
                    chunk = os.read(p.stdout.fileno(), 65536)
                    if not chunk or len(buf) > 2_000_000:
                        break
                    buf += chunk
                    continue
                line, buf = buf.split(b"\n", 1)
                reply = json.loads(line)
                if reply.get("id") == num:
                    if not isinstance(reply.get("result"), dict):
                        raise ValueError("MCP request failed")
                    return reply["result"]
            raise ValueError("MCP response missing or timeout")

        try:
            hello = send(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "agentc", "version": "0.2"},
                },
                1,
            )
            if not hello.get("protocolVersion"):
                raise ValueError("Invalid MCP initialization")
            send("notifications/initialized", {})
            tools = send("tools/list", {}, 2).get("tools")
            if not isinstance(tools, list):
                raise TypeError("Invalid MCP tools list")
            return {
                "server": name,
                "connected": True,
                "tool_count": len(tools),
                "protocol": hello["protocolVersion"],
            }
        finally:
            p.kill()
