"""Read bounded, project-local evidence. Never execute or quote project text."""

import json
import re
from pathlib import Path

MANIFESTS = {
    "package.json": "Node.js ecosystem",
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "go.mod": "Go",
    "Cargo.toml": "Rust",
    "pubspec.yaml": "Dart",
    "composer.json": "PHP",
    "Gemfile": "Ruby",
}
PACKAGES = {
    "react": "React",
    "next": "Next.js",
    "vue": "Vue",
    "express": "Express",
    "react-native": "React Native",
    "@angular/core": "Angular",
}
LOCKS = {
    "package-lock.json": "npm",
    "yarn.lock": "yarn",
    "pnpm-lock.yaml": "pnpm",
    "bun.lock": "bun",
    "bun.lockb": "bun",
}
INTERFACES = {
    "openapi.json": "OpenAPI",
    "openapi.yaml": "OpenAPI",
    "openapi.yml": "OpenAPI",
    "swagger.json": "Swagger",
    "schema.graphql": "GraphQL",
}


def _files(directory, pattern):
    if not directory.is_symlink() and directory.is_dir():
        for path in sorted(directory.glob(pattern)):
            if not path.is_symlink() and path.is_file():
                yield path


def _read(path):
    try:
        with path.open("rb") as stream:
            return stream.read(256 * 1024).decode("utf-8")
    except (OSError, UnicodeError):
        return ""


def inspect_project(root: Path) -> dict:
    """Inventory supported markers, without walking unrelated workspaces."""
    if root.is_symlink():
        return {"evidence": [], "constraints": [], "conflicts": []}
    evidence = []
    constraints = []
    conflicts = []

    def observe(kind, value, path):
        evidence.append(
            {"kind": kind, "value": value, "source": path.relative_to(root).as_posix()}
        )

    def manager(value, path):
        constraints.append(
            {"kind": "package_manager", "value": value, "source": path.name}
        )

    for path in _files(root, "*"):
        if path.name in {"main.py", "app.py", "manage.py", "__main__.py"}:
            observe("entry_point", "Python candidate", path)
        if path.name == "requirements.txt":
            requirements = _read(path)
            for framework in ("Django", "FastAPI", "Flask"):
                if re.search(
                    rf"^[ \t]*{framework}(?=[\s\[<>=!~;@]|$)",
                    requirements,
                    re.IGNORECASE | re.MULTILINE,
                ):
                    observe("technology", framework, path)
        if path.name in LOCKS:
            manager(LOCKS[path.name], path)
        if path.name in {"AGENTS.md", "CLAUDE.md", "README.md"}:
            observe("document", "Project guidance", path)
            for match in re.finditer(
                r"^[ \t*-]*(?:use|استخدم) (npm|pnpm|yarn|bun)\b",
                _read(path),
                re.IGNORECASE | re.MULTILINE,
            ):
                manager(match[1].lower(), path)
        if path.name in MANIFESTS:
            observe("technology", MANIFESTS[path.name], path)
        if path.name == "package.json":
            try:
                package = json.loads(_read(path))
            except (ValueError, RecursionError):
                continue
            if isinstance(package, dict):
                declared = package.get("packageManager")
                if (
                    isinstance(declared, str)
                    and declared.partition("@")[0] in LOCKS.values()
                ):
                    manager(declared.partition("@")[0], path)
                for key, label in PACKAGES.items():
                    if any(
                        isinstance(package.get(group), dict) and key in package[group]
                        for group in ("dependencies", "devDependencies")
                    ):
                        observe("technology", label, path)

    if len({item["value"] for item in constraints}) > 1:
        conflicts.append(
            {
                "reason": "Review conflicting package managers",
                "sources": sorted({item["source"] for item in constraints}),
            }
        )

    docs = root / "docs"
    for directory in (root, docs, root / "api"):
        for path in _files(directory, "*"):
            if path.name in INTERFACES:
                observe("interface", INTERFACES[path.name], path)

    if not docs.is_symlink():
        for path in _files(docs / "adr", "[0-9]*.md"):
            title = _read(path).partition("\n")[0]
            choice = re.fullmatch(
                r"# (?:Use|Adopt) (PostgreSQL|SQLite|MySQL|MongoDB)",
                title.strip(),
                re.IGNORECASE,
            )
            observe(
                "decision",
                choice[1] if choice else "Architecture decision record",
                path,
            )
    return {"evidence": evidence, "constraints": constraints, "conflicts": conflicts}
