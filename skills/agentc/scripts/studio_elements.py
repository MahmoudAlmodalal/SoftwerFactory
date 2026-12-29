"""Isolated transforms and operator-pinned connectors. Only called by the coordinator."""

import http.client
import importlib.machinery
import importlib.util
import json
import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import isolation
import managers
from customize import check
from design_gate import fingerprint

MAX_RESULT = 65536
PYTHON = ["/usr/bin/python3", "-I", "-S", "worker.py"]
PRELUDE = """import json
from pathlib import Path
payload=json.loads(Path("input.json").read_text())
data,inputs=payload["data"],payload["inputs"]
"""
WRITE_RESULT = '\nPath("result.json").write_text(json.dumps(output, allow_nan=False))\n'


def engine():
    module = importlib.util.find_spec("_quickjs")
    if not module:
        cache = Path.home() / ".cache/agentc-tools/quickjs-1.19.4"
        module = importlib.machinery.PathFinder.find_spec("_quickjs", [str(cache)])
    return Path(module.origin) if module and module.origin else None


def _isolated(node, context):
    with tempfile.TemporaryDirectory(prefix="agentc-transform-") as tmp:
        folder = Path(tmp)
        payload = {"data": node.get("input", {}), "inputs": context.get("inputs", {})}
        (folder / "input.json").write_text(json.dumps(payload, allow_nan=False))
        source = node["code"]
        if node["language"] == "javascript":
            extension = engine()
            check(extension, "Install quickjs in the Studio Python environment")
            shutil.copyfile(extension, folder / extension.name)
            (folder / "step.js").write_text(source)
            source = """import sys
sys.path.insert(0,'.')
import _quickjs
js=_quickjs.Context()
js.set_memory_limit(32 << 20)
args=json.dumps(data)+','+json.dumps(inputs)
body=Path('step.js').read_text()
output=json.loads(js.eval('JSON.stringify((function(data,inputs){'+body+'})('+args+'))'))
"""
        else:
            check(node["language"] == "python", "Unsupported language")
        (folder / "worker.py").write_text(PRELUDE + source + WRITE_RESULT)
        report = isolation.run(folder, PYTHON, timeout=5)
        if report["status"] != "passed":
            return {"status": "failure", "output": report, "used": 0}
        out = folder / "result.json"
        check(
            not out.is_symlink()
            and out.is_file()
            and out.stat().st_nlink == 1
            and out.stat().st_size <= MAX_RESULT,
            "Invalid transform output",
        )
        return {"status": "success", "output": json.loads(out.read_text()), "used": 0}


def connector(root, home, node):
    path = home / ".config/agentc/connectors.json"
    check(
        path.resolve() == path
        and not path.is_relative_to(root)
        and path.is_file()
        and path.stat().st_uid == os.getuid()
        and not path.stat().st_mode & 0o022,
        "Expected operator-owned connectors.json outside the project",
    )
    entry = json.loads(path.read_text()).get(node.get("connector"))
    check(
        isinstance(entry, dict) and entry.get("kind") == node["kind"],
        "Unregistered connector",
    )
    if entry["kind"] == "mcp" and "server" in entry:
        import studio_connectors

        entry = studio_connectors.resolve_mcp(root, home, entry)
    if node["kind"] in ("cli", "mcp"):
        argv = entry["argv"]
        check(
            isinstance(argv, list)
            and argv
            and all(isinstance(a, str) for a in argv)
            and Path(argv[0]).is_absolute()
            and not Path(argv[0]).resolve().is_relative_to(root),
            "Expected a fixed absolute command outside the project",
        )
        if node["kind"] == "mcp":
            check(
                isinstance(entry.get("tool"), str) and entry["tool"],
                "Missing tool name",
            )
    elif node["kind"] == "api":
        url = urlsplit(entry["url"])
        check(
            url.scheme == "https"
            and url.hostname
            and not url.username
            and not url.fragment
            and entry.get("method") in ("GET", "POST"),
            "Expected a fixed HTTPS endpoint",
        )
    else:
        raise ValueError("Unknown connector type")
    return fingerprint(entry), entry


def _http(entry, arguments):
    url = urlsplit(entry["url"])
    path = (url.path or "/") + ("?" + url.query if url.query else "")
    with_body = entry["method"] == "POST"
    check(with_body or not arguments, "GET uses fixed URL without arguments")
    conn = http.client.HTTPSConnection(url.hostname, url.port, timeout=10)
    try:
        conn.request(
            entry["method"],
            path,
            body=json.dumps(arguments).encode() if with_body else None,
            headers={"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if not 200 <= response.status < 300:
            return {"status": "unknown", "output": {"http": response.status}, "used": 0}
        data = response.read(MAX_RESULT + 1)
        check(len(data) <= MAX_RESULT, "Response too large")
        return {
            "status": "success",
            "output": json.loads(data) if data else {},
            "used": 0,
        }
    finally:
        conn.close()


def execute(root, home, node, context):
    kind = node["kind"]
    if kind == "code":
        return _isolated(node, context)
    pin, entry = connector(root, home, node)
    check(node.get("pin") == pin, "Connector changed since approval")
    args = node.get("input", {})
    check(isinstance(args, dict), "Expected object input")
    if kind == "cli":
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "input.json").write_text(json.dumps(args))
            report = isolation.run(folder, entry["argv"])
            return {
                "status": "success" if report["status"] == "passed" else "failure",
                "output": report,
                "used": 0,
            }
    try:
        if kind == "api":
            return _http(entry, args)
        result = managers.call_registered(root, home, entry, args)
        check(len(json.dumps(result)) <= MAX_RESULT, "Response too large")
        return {
            "status": "failure" if result.get("isError") else "success",
            "output": result,
            "used": 0,
        }
    except (OSError, ValueError, TypeError, http.client.HTTPException):
        # An external write may already have taken effect. Never retry blindly.
        return {"status": "unknown", "output": "Confirm the external result", "used": 0}
