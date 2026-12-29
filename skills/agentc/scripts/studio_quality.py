"""Bounded static discovery and operator-selected, fixed Studio checks."""

import hashlib
import json
import os
import re
import stat
import subprocess
import textwrap
from pathlib import Path

SKIP = {".git", ".agentc", ".venv", "node_modules", "__pycache__", "vendor", "dist"}
EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".json",
    ".yml",
    ".yaml",
    ".md",
    ".toml",
    ".go",
    ".rs",
    ".java",
    ".css",
    ".html",
}
IMPACT = {
    "python-syntax": "Catch Python syntax errors before execution",
    "json-syntax": "Catch malformed JSON files",
    "conflicts": "Detect unresolved merge markers in source files",
}


def _snapshot(root):
    files = {}
    remaining = 4096
    budget = 16 << 20

    def visit(folder, prefix="", depth=0):
        nonlocal remaining, budget
        with os.scandir(folder) as entries:
            for entry in entries:
                remaining -= 1
                if remaining < 0 or depth > 12:
                    raise ValueError("Project exceeds inspection limits")
                if entry.name in SKIP or entry.is_symlink():
                    continue
                name = prefix + entry.name
                if entry.is_dir(follow_symlinks=False):
                    child = os.open(
                        entry.name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder
                    )
                    try:
                        visit(child, name + "/", depth + 1)
                    finally:
                        os.close(child)
                elif Path(name).suffix in EXTENSIONS and entry.is_file(
                    follow_symlinks=False
                ):
                    fd = os.open(
                        entry.name,
                        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                        dir_fd=folder,
                    )
                    with os.fdopen(fd, "rb") as stream:
                        info = os.fstat(fd)
                        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                            raise ValueError("Unsupported project file")
                        content = stream.read(min(1 << 20, budget) + 1)
                        budget -= len(content)
                        if budget < 0 or len(content) > 1 << 20:
                            raise ValueError("Project exceeds inspection limits")
                        files[name] = content

    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        visit(fd)
    finally:
        os.close(fd)
    return files


def _jobs(content):
    """Only literal job names in conventionally indented Actions files are hints."""
    inside = False
    current = ""
    for line in content.decode("utf-8", "replace").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            if inside:
                break
            inside = line.rstrip() == "jobs:"
        elif inside:
            match = re.fullmatch(r"  ([A-Za-z][A-Za-z0-9_-]{0,63}):\s*", line)
            if match:
                if current:
                    yield current
                current = match[1]
            elif current and line.startswith("    name:"):
                name = line[9:].strip().strip("\"'")
                current = (
                    name
                    if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _./:()-]{0,99}", name)
                    else ""
                )
    if current:
        yield current


def _discover(files):
    found = {}
    jobs = set()
    suggested = {"conflicts"}
    for name, blob in sorted(files.items()):
        path = Path(name)
        if path.suffix == ".py":
            suggested.add("python-syntax")
            if path.match("test*.py") or path.match("*_test.py"):
                found.setdefault("python-tests", name)
        if re.search(r"\.(test|spec)\.[jt]sx?$", name):
            found.setdefault("js-tests", name)
        if path.match("*_test.go"):
            found.setdefault("go-tests", name)
        if path.suffix == ".json":
            suggested.add("json-syntax")
        if path.name == "package.json":
            try:
                scripts = json.loads(blob).get("scripts")
            except (ValueError, AttributeError, RecursionError):
                continue
            if isinstance(scripts, dict):
                for key, command in scripts.items():
                    if (
                        re.fullmatch(
                            r"(?:test|lint|typecheck|build|format|check|e2e)(?::[\w-]{1,30})?",
                            key,
                        )
                        and isinstance(command, str)
                        and command.strip()
                    ):
                        found.setdefault("npm:" + key, name)
        if path.parent == Path(".github/workflows") and path.suffix in (
            ".yaml",
            ".yml",
        ):
            found.setdefault("GitHub Actions", name)
            if len(jobs) < 64:
                for job in _jobs(blob):
                    jobs.add(job)
                    if len(jobs) >= 64:
                        break
    return {
        "jobs": sorted(jobs),
        "found": dict(list(found.items())[:64]),
        "suggestions": {
            key: {"impact": IMPACT[key], "cost": "Up to 10s locally or one Actions job"}
            for key in sorted(suggested)
        },
    }


def request(root, home, action, data):
    import studio_permissions
    from studio_api import Workspace

    if action == "quality.discover":
        inventory = _discover(_snapshot(root))
        for key in IMPACT:
            path = root / ".agentc/checks" / f"{key}.py"
            if path.resolve() == path and path.is_file():
                inventory["found"][key] = str(path.relative_to(root))
        return inventory
    if action == "quality.prepare":
        return _prepare(root, home, validate([data.get("check")])[0])
    if action == "quality.run":
        files = _snapshot(root)
        checks = validate(data.get("checks"))
        studio = Workspace(root, home).state()["saved"].get("studio", {})
        revision = _digest(files, checks)
        permission = studio_permissions.authorize(
            root,
            home,
            operation="check",
            target="Local pre-merge trial "
            + ", ".join(
                r["id"]
                for r in checks
                if r["stage"] == "pre" and r["runner"] == "local"
            ),
            revision=revision,
            run=revision,
            project=studio.get("permissions"),
        )
        if not permission["allowed"]:
            return {"status": permission["reason"], "permission": permission}
        return execute(root, home, {}, {"checks": checks, "files": files})
    raise ValueError("Unknown quality action")


def _digest(files, payload):
    snapshot = [(k, hashlib.sha256(v).hexdigest()) for k, v in sorted(files.items())]
    return hashlib.sha256(
        json.dumps([payload, snapshot], sort_keys=True).encode()
    ).hexdigest()


def validate(checks):
    if not isinstance(checks, list) or len(checks) > 64:
        raise ValueError("Expected up to 64 checks")
    seen = set()
    for row in checks:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "stage", "required", "runner"}
            or not isinstance(row["id"], str)
            or not re.fullmatch(r"[A-Za-z0-9][a-zA-Z0-9 _./:()-]{0,99}", row["id"])
            or row["stage"] not in ("pre", "post")
            or row["runner"] not in ("local", "github")
            or type(row["required"]) is not bool
            or (row["stage"], row["id"]) in seen
        ):
            raise ValueError("Invalid or duplicate check")
        seen.add((row["stage"], row["id"]))
    return checks


def _script(key):
    operation = {
        "python-syntax": "compile(path.read_bytes(), str(path), 'exec')",
        "json-syntax": "json.loads(path.read_bytes())",
        "conflicts": "assert not re.search(rb'^(?:<<<<<<< |>>>>>>> )', path.read_bytes(), re.M)",
    }[key]
    extensions = {"python-syntax": [".py"], "json-syntax": [".json"]}.get(
        key, sorted(EXTENSIONS)
    )
    return f"""import json, re
from pathlib import Path
count = 0
for path in Path('.').rglob('*'):
    if set(path.parts).intersection({sorted(SKIP)!r}) or path.is_symlink():
        continue
    if path.suffix in {extensions!r} and path.is_file():
        try:
            {operation}
        except Exception:
            raise SystemExit('Check failed') from None
        count += 1
if not count:
    raise SystemExit('No applicable files')
"""


def _local(files, key):
    import quality

    if key not in IMPACT or key not in _discover(files)["suggestions"] or not files:
        return "unavailable"
    ok = quality.isolated_check(
        files, ["/usr/bin/python3", "-I", "-S", "-c", _script(key)]
    )
    return "passed" if ok else "failed"


def execute(root, home, node, context):
    """Only the coordinator may provide the authenticated revision and GitHub observations."""
    import quality_provider

    phase = node.get("phase", "pre")
    sha = context.get("sha")
    github = context.get("github") or {}
    pinned = isinstance(sha, str) and re.fullmatch("(?:[a-f0-9]{40}|[a-f0-9]{64})", sha)
    selected = [
        row
        for row in validate(context.get("checks", []))
        if row["stage"] == phase
        and (not node.get("check") or node["check"] == row["id"])
    ]
    results = []
    files = None if sha else context.get("files")
    for row in selected:
        status = "unavailable"
        if row["runner"] == "github":
            if pinned and github.get("sha") == sha:
                observed = github.get("github_checks", {}).get(row["id"])
                if observed in ("passed", "failed"):
                    status = observed
        elif pinned or (phase == "pre" and not sha):
            try:
                if files is None:
                    files = (
                        quality_provider._tree(
                            root,
                            sha,
                            factory_aliases=context.get("factory",False) or Path(root).resolve()
                            == Path(__file__).resolve().parents[3],
                        )[0]
                        if pinned
                        else _snapshot(root)
                    )
                status = _local(files, row["id"])
            except (ValueError, OSError, subprocess.SubprocessError):
                files = {}
        results.append(dict(row, status=status))
    required = [r["status"] for r in results if r["required"]]
    status = "passed"
    if "failed" in required:
        status = "failed"
    elif "unavailable" in required or not any(r["status"] == "passed" for r in results):
        status = "unavailable"
    report = {"results": results, "status": status, "sha": sha if pinned else None}
    if phase == "post" and any(r["status"] == "failed" for r in results):
        report.update(recommendation="repair-or-revert", approval_required=True)
    return report


def _workflow(check, script, primary):
    event = "pull_request" if check["stage"] == "pre" else "push"
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,128}", primary):
        raise ValueError("Invalid primary branch")
    return f"""name: AgentC {check["id"]}
"on":
  {event}:
    branches: [{json.dumps(primary)}]
permissions:
  contents: read
jobs:
  check:
    name: {check["id"]}
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683
        with:
          persist-credentials: false
      - run: |
          python3 -I -S - <<'PY'
{textwrap.indent(script.rstrip(), "          ")}
          PY
"""


def _prepare(root, home, check):
    import studio_permissions
    from studio_api import Workspace

    files = _snapshot(root)
    key = check["id"]
    if key not in _discover(files)["suggestions"]:
        raise ValueError("Select an applicable built-in check")
    studio = Workspace(root, home).state()["saved"].get("studio", {})
    content = _script(key)
    name = f".agentc/checks/{key}.py"
    if check["runner"] == "github":
        name = f".github/workflows/agentc-{key}-{check['stage']}.yml"
        content = _workflow(
            check, content, studio.get("github", {}).get("primary") or "main"
        )
    path = root / name
    if path.resolve() != path or path.is_symlink() or path.exists():
        raise ValueError("Refusing linked or existing check path")
    revision = _digest(files, [check, content])
    permission = studio_permissions.authorize(
        root,
        home,
        operation="check.prepare",
        target=name,
        revision=revision,
        run=revision,
        project=studio.get("permissions"),
        element={"check.prepare": "each"},
        effects=[{"operation": "code", "target": name}],
    )
    if not permission["allowed"]:
        return {
            "status": permission["reason"],
            "path": name,
            "permission": permission,
            "preview": content,
        }
    status = _local(files, key)
    if status != "passed":
        return {"status": status}
    _create(root, Path(name), content)
    return {"status": "prepared", "path": name}


def _create(root, relative, content):
    """Create only the reviewed file, even if directories change during the trial."""
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    folder = os.open(root, flags)
    try:
        for part in relative.parent.parts:
            try:
                os.mkdir(part, mode=0o755, dir_fd=folder)
            except FileExistsError:
                pass
            child = os.open(part, flags, dir_fd=folder)
            os.close(folder)
            folder = child
        fd = os.open(
            relative.name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o644,
            dir_fd=folder,
        )
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
    finally:
        os.close(folder)
