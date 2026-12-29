"""Local routing, redacted readiness and opt-in MCP stdio handshake."""

import hashlib
import json
import os
import re
import selectors
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import subscription

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

TOOL_CONFIGS = {
    "codex": ".codex/config.toml",
    "claude": ".claude.json",
    "gemini": ".gemini/settings.json",
    "opencode": ".config/opencode/opencode.json",
    "agy": ".gemini/antigravity-cli/settings.json",
}
TOOLS = tuple(TOOL_CONFIGS)
SERVERS = {
    "playwright-mcp": "playwright",
    "github-mcp-server": "github",
    "chrome-devtools-mcp": "chrome-devtools",
    "supabase-mcp": "supabase",
    "context7": "context7",
}


def team(plan, prefs, home=None):
    detected = [x for x in TOOLS if shutil.which(x)]
    allowed = prefs.get("allowed", list(TOOLS))
    if not isinstance(allowed, list) or any(x not in TOOLS for x in allowed):
        raise ValueError("Invalid routing allowlist")
    models = prefs.get("models", {})
    if not isinstance(models, dict) or set(models) - set(allowed).intersection(subscription.COMMANDS):
        raise ValueError("Expected models for allowed agents")
    for host, model in models.items():
        subscription.command(host, model)
    unavailable = prefs.get("unavailable", [])
    if not isinstance(unavailable, list) or any(x not in TOOLS for x in unavailable):
        raise ValueError("Invalid unavailable tools")
    pool = [x for x in dict.fromkeys(allowed) if x in detected and x not in unavailable
            and (x not in ("agy", "opencode") or models.get(x))]
    scores = prefs.get("scores", {})
    if not isinstance(scores, dict) or any(
        k not in TOOLS or type(v) not in (int, float) or not 0 <= v <= 100
        for k, v in scores.items()
    ):
        raise ValueError("Tool scores must be in [0, 100]")
    costs = prefs.get("costs", {})
    if not isinstance(costs, dict) or any(
        k not in TOOLS or type(v) not in (int, float) or not 0 <= v < float("inf")
        for k, v in costs.items()
    ):
        raise ValueError("Tool costs must be finite and nonnegative")
    pool.sort(key=lambda x: (-scores.get(x, 0), costs.get(x, float("inf"))))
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
        "readiness": {
            name: {
                "detected": name in detected,
                "configured": (home / path).is_file() if home else None,
                "connected": False,
                "authorized": False,
            }
            for name, path in TOOL_CONFIGS.items()
        },
        "ranked": pool,
        "models": models,
        "blocked": not pool,
        "roles": members,
        "token_limit": budget,
        "execution": "proposal-only",
    }


def assign(work):
    """Allocate the total ceiling once, including planning and review tasks."""
    team_plan = work["team"]
    roles = {r["role"]: r for r in team_plan["roles"]}
    tasks = work["backlog"]["tasks"]
    budget = team_plan["token_limit"]
    if budget and budget < len(tasks):
        raise ValueError("Token budget cannot cover all tasks")
    for i, t in enumerate(sorted(tasks, key=lambda item: item["id"])):
        role = roles[t["role"]]
        t["tool"] = role["tool"]
        if role["tool"] in team_plan.get("models", {}):
            t["model"] = team_plan["models"][role["tool"]]
        t["session"] = role["session"]
        t["token_ceiling"] = (
            budget // len(tasks) + int(i < budget % len(tasks)) if budget else None
        )
        t["repair_reserve"] = (t["token_ceiling"] or 0) // 5 if t["role"] == "Developer" else 0


def fallback(task, team_plan, accounts):
    """Reassign after quota exhaustion using trusted, current account evidence."""
    ceiling = task.get("token_ceiling")
    used = task.get("tokens_used")
    if type(ceiling) is not int or type(used) is not int or not 0 <= used < ceiling:
        raise PermissionError("No verified remaining task budget")
    exhausted = [*task.get("exhausted", []), task["tool"]]
    for tool in team_plan["ranked"]:
        account = accounts.get(tool, {})
        if (
            tool in TOOLS
            and (tool not in ("agy", "opencode") or team_plan.get("models", {}).get(tool))
            and tool not in exhausted
            and account.get("auth") == subscription.billing(tool)
            and account.get("confirmed") is True
            and account.get("available") is True
        ):
            updated = {
                **task,
                "tool": tool,
                "exhausted": exhausted,
                "tokens_remaining": ceiling - used,
            }
            updated.pop("model", None)
            if tool in team_plan.get("models", {}):
                updated["model"] = team_plan["models"][tool]
            return updated
    raise PermissionError("No approved subscription fallback available")


def _project_settings(home, root):
    key = hashlib.sha256(os.fsencode(root.resolve())).hexdigest()
    path = home.resolve() / ".agentc" / "integrations" / (key + ".json")
    if path.resolve() != path or path.is_relative_to(root.resolve()):
        raise ValueError("Expected private settings outside the project")
    return path


def servers(home, root=None):
    configs = {}
    errors = []
    sources = [
        (home / ".claude.json", "mcpServers", json),
        (home / ".codex/config.toml", "mcp_servers", tomllib),
    ]
    if root is not None and not home.resolve().is_relative_to(root.resolve()):
        sources.append((_project_settings(home, root), "mcpServers", json))
    for path, key, loader in sources:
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


def _credentials(row):
    names = row.get("env_vars", [])
    if not isinstance(names, list):
        raise TypeError("Invalid environment references")
    if "bearer_token_env_var" in row:
        names = [*names, row["bearer_token_env_var"]]
    if any(not isinstance(n, str) or not n.isidentifier() for n in names):
        raise ValueError("Invalid environment references")
    return {n: os.environ[n] for n in names}


def integrations(plan, home, root=None):
    config, errors = servers(home, root)
    output = []
    for item in plan["proposals"]:
        if item["kind"] != "MCP":
            continue
        name = SERVERS.get(item["id"], item["id"])
        name = next((k for k in [name, item["id"]] if k in config), name)
        row = config.get(name, (None, {}))[1]
        status = "not-configured"
        cmd = row.get("command")
        detected = bool(
            isinstance(cmd, str) and cmd and "\0" not in cmd and shutil.which(cmd)
        )
        if name in config:
            if row.get("enabled") is False or row.get("disabled") is True:
                status = "disabled"
            elif row.get("url"):
                status = "remote-unverified"
            elif detected:
                status = "command-found"
            else:
                status = "missing-command"
            if status in ("command-found", "remote-unverified"):
                try:
                    if not all(_credentials(row).values()):
                        status = "missing-credentials"
                except (TypeError, ValueError, KeyError):
                    status = "missing-credentials"
        output.append(
            {
                "id": item["id"],
                "server": name,
                "status": status,
                "detected": detected,
                "configured": name in config,
                "connected": False,
                "authorized": False,
            }
        )
    return {"servers": output, "unreadable": errors}


def setup_mcp(spec, root, home, approval=None, timeout=8):
    """Preview a project override, probe it in memory, then commit atomically."""
    path = _project_settings(home, root)
    if not isinstance(spec, dict) or set(spec) - {"name", "command", "env_vars"}:
        raise ValueError("Only name, command and environment names are accepted")
    name, cmd = spec.get("name"), spec.get("command")
    names = spec.get("env_vars", [])
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", name)
        or not isinstance(cmd, str)
        or not Path(cmd).is_absolute()
        or Path(cmd).resolve().is_relative_to(root.resolve())
        or not shutil.which(cmd)
        or not isinstance(names, list)
        or any(not isinstance(n, str) or not n.isidentifier() for n in names)
    ):
        raise ValueError(
            "Expected server name, absolute external executable and environment names"
        )
    previous = path.read_bytes() if path.exists() else b'{"mcpServers":{}}'
    rows = json.loads(previous)["mcpServers"]
    before = rows.get(name)
    row = {"command": cmd, "env_vars": names}
    preview = {
        "project": str(root.resolve()),
        "before": {
            "name": name,
            "command": before["command"],
            "env_vars": before["env_vars"],
        }
        if before
        else None,
        "after": {"name": name, **row},
        "permissions": ["start-stdio", "initialize", "tools/list"],
        "executable_sha256": hashlib.sha256(Path(cmd).read_bytes()).hexdigest(),
    }
    digest = hashlib.sha256(
        previous + json.dumps(preview, sort_keys=True).encode()
    ).hexdigest()
    if approval is None:
        return {**preview, "digest": digest}
    if approval != digest:
        raise ValueError("Setup requires approval of the current preview")
    result = _probe(name, root, home, path, row, timeout)
    rows[name] = row
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        staged = Path(out.name)
    try:
        staged.write_text(json.dumps({"mcpServers": rows}))
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)
    return result


def probe(name, root, home, timeout=8):
    """Start one explicitly named user-configured local server. No tool calls."""
    config, _ = servers(home, root)
    if name not in config:
        raise ValueError("Not configured in user settings")
    path, row = config[name]
    return _probe(name, root, home, path, row, timeout)


def call_registered(root, home, entry, arguments):
    """Invoke only the tool pinned in a reviewed, operator-owned connector."""
    command, *args = entry["argv"]
    return _probe(entry["tool"], root, home, home / ".config/agentc/connectors.json",
                  {"command":command, "args":args}, 10, arguments)


def _probe(name, root, home, path, row, timeout, arguments=None):
    cmd = row.get("command", "")
    exe = shutil.which(cmd) if isinstance(cmd, str) and "\0" not in cmd else None
    args = row.get("args", [])
    if (
        path.resolve().is_relative_to(root.resolve())
        or not exe
        or Path(exe).resolve().is_relative_to(root.resolve())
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
    try:
        credentials = _credentials(row)
    except KeyError:
        raise ValueError("Missing credentials") from None
    if not all(credentials.values()):
        raise ValueError("Missing credentials")
    env.update(credentials)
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
                if not isinstance(reply, dict):
                    raise TypeError("Invalid MCP response")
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
            protocol = hello.get("protocolVersion")
            capabilities = hello.get("capabilities", {"tools": {}})
            if (
                not isinstance(protocol, str)
                or not re.fullmatch(r"\d{4}-\d\d-\d\d", protocol)
                or not isinstance(capabilities, dict)
            ):
                raise ValueError("Invalid MCP initialization")
            send("notifications/initialized", {})
            tools = (
                send("tools/list", {}, 2).get("tools")
                if "tools" in capabilities
                else []
            )
            if not isinstance(tools, list):
                raise TypeError("Invalid MCP tools list")
            if arguments is not None:
                if not any(tool.get("name")==name for tool in tools if isinstance(tool, dict)):
                    raise ValueError("Registered MCP tool unavailable")
                return send("tools/call", {"name":name, "arguments":arguments}, 3)
            return {
                "server": name,
                "connected": True,
                "authorized": False,
                "capabilities": sorted(
                    {"tools", "resources", "prompts", "logging"} & capabilities.keys()
                ),
                "tool_count": len(tools),
                "protocol": protocol,
            }
        finally:
            p.kill()


def choose_connector(operation, candidates):
    """Select one scoped grant without contacting any service."""
    if (
        not isinstance(operation, dict)
        or any(
            not isinstance(operation.get(k), str) or not operation[k].strip()
            for k in ("project", "task", "scope")
        )
        or not isinstance(candidates, list)
    ):
        raise ValueError("Expected a project, task, scope and list of connectors")
    eligible = []
    seen = set()
    for row in candidates:
        if not isinstance(row, dict):
            raise TypeError("Invalid connector")
        identity = row.get("id")
        if not isinstance(identity, str) or not identity.strip() or identity in seen:
            raise ValueError("Expected a unique connector ID")
        seen.add(identity)
        scopes = row.get("scopes")
        cost, reliability = row.get("context_cost"), row.get("reliability")
        if (
            row.get("kind") in ("MCP", "CLI", "API")
            and row.get("project") == operation["project"]
            and row.get("task") == operation["task"]
            and row.get("connected") is True
            and row.get("authorized") is True
            and isinstance(scopes, list)
            and all(isinstance(s, str) for s in scopes)
            and operation["scope"] in scopes
            and type(cost) in (int, float)
            and 0 <= cost < float("inf")
            and type(reliability) in (int, float)
            and 0 <= reliability <= 1
        ):
            rank = (len(set(scopes)), cost, -reliability, identity)
            grant = {
                "id": identity, "kind": row["kind"], "project": operation["project"],
                "task": operation["task"], "scopes": [operation["scope"]],
            }
            eligible.append((rank, grant))
    if not eligible:
        raise PermissionError("No connected connector authorized for this operation")
    return min(eligible)[-1]


def dispatch(operation, candidates, send):
    """Send once. A denial or ambiguous result must reach the caller unchanged."""
    return send(choose_connector(operation, candidates), operation)
