"""Local, data-only extension registry. No plugin code or dependencies are run."""

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

import yaml

PACKS = Path(__file__).resolve().parents[3] / "packs"
_DOMAINS = {
    p.parent.name: yaml.safe_load(p.read_text()) for p in PACKS.glob("*/manifest.yaml")
}
DOMAIN_FIELDS = {"domain"} | {
    key for pack in _DOMAINS.values() for key in pack["en"]["questions"]
}


def domain_pack(a):
    name = a.get("domain")
    if not name:
        return {}
    if not isinstance(name, str) or name not in _DOMAINS:
        raise ValueError("unknown domain")
    pack = _DOMAINS[name]
    lang = "en" if a.get("conversation_language") == "en" else "ar"
    return dict(deepcopy(pack[lang]), id=name, expert_review=pack["expert_review"])


def domain_questions(a):
    return domain_pack(a).get("questions", {})


def _valid(pattern, value):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("invalid plugin metadata or path")
    return value


def _slug(name):
    return _valid(r"[a-z0-9][a-z0-9-]{0,99}", name)


def _version(value):
    return tuple(
        map(int, _valid(r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}", value).split("."))
    )


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _snapshot(path):
    files = {}
    total = 0
    if path.is_symlink() or not path.is_dir():
        raise ValueError("invalid package directory")
    for p in sorted(path.rglob("*")):
        if p.is_symlink():
            raise ValueError("symlink in package")
        if p.is_dir():
            continue
        total += p.stat().st_size
        if total > 4_000_000 or len(files) >= 200 or not p.is_file():
            raise ValueError("unsupported plugin size or file type")
        files[p.relative_to(path).as_posix()] = p.read_bytes()
    m = yaml.safe_load(files.get("manifest.yaml", b""))
    if not isinstance(m, dict) or type(m.get("api")) is not int or m["api"] != 1:
        raise ValueError("missing manifest or incompatible plugin API")
    _slug(m.get("id"))
    _version(m.get("version"))
    for key in ("license", "source"):
        _valid(r"\S.*", m.get(key))
    deps = m.get("requires", {})
    templates = m.get("template_dependencies", {})
    if not all(isinstance(field, dict) for field in (deps, templates)):
        raise ValueError("invalid dependencies")
    for name, version in deps.items():
        _slug(name)
        _version(version)
    for name, items in templates.items():
        _slug(name)
        if not isinstance(items, list) or not all(
            isinstance(x, str) and x.strip() for x in items
        ):
            raise ValueError("invalid template dependencies")
    hashes = {k: _hash(v) for k, v in files.items()}
    meta = {k: m[k] for k in ("id", "version", "license", "source")}
    return dict(
        meta,
        requires=deps,
        template_dependencies=templates,
        files=hashes,
        sha256=_hash(json.dumps(hashes, sort_keys=True).encode()),
    ), files


def inspect(path):
    return _snapshot(path)[0]


def _child(root, name):
    if Path(name).is_absolute() or ".." in Path(name).parts:
        raise ValueError("unsafe path")
    for part in Path(name).parts:
        root = root / part
        if root.is_symlink():
            raise ValueError("symlink in project path")
    return root


def _registry(root):
    path = _child(root, ".agentc/plugins.lock")
    state = json.loads(path.read_text()) if path.exists() else {}
    try:
        for name, versions in state.items():
            if not versions:
                raise ValueError("empty plugin history")
            for version in versions:
                digest = _hash(json.dumps(version["files"], sort_keys=True).encode())
                if name != version["id"] or version["sha256"] != digest:
                    raise ValueError("invalid plugin lock")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("invalid plugin lock") from exc
    return path, state


def _save(path, state):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        json.dump(state, out, sort_keys=True, indent=2)
    Path(out.name).replace(path)


def _location(root, name, item):
    digest = _valid("[0-9a-f]{64}", item["sha256"])
    return _child(root, f".agentc/plugins/{_slug(name)}/{digest}")


def _validate(root, state, incoming=None):
    active = {name: versions[-1] for name, versions in state.items()}
    visited = set()
    pending = set()
    owners = {}

    def visit(name):
        if name in pending:
            raise ValueError("dependency cycle")
        if name in visited:
            return
        if name not in active:
            raise ValueError(f"missing dependency {name}")
        pending.add(name)
        item = active[name]
        for dep in item["requires"]:
            visit(dep)
        pending.remove(name)
        visited.add(name)

    for name in active:
        visit(name)
    for name, item in active.items():
        if name != incoming and inspect(_location(root, name, item)) != item:
            raise ValueError(f"altered plugin {name}")
        for dep, version in item["requires"].items():
            if version != active[dep]["version"]:
                raise ValueError(f"incompatible dependency {dep}")
        for file in item["files"]:
            parts = file.split("/")
            if len(parts) > 1 and parts[0] in {"skills", "agents", "workflows"}:
                component = "/".join(parts[:2])
                if owners.setdefault(component, name) != name:
                    raise ValueError(f"plugin conflict {component}")


def install(root, path, digest, *, update=False):
    meta, files = _snapshot(path)
    if meta["sha256"] != digest:
        raise ValueError("package differs from approved digest")
    name = meta["id"]
    lock, state = _registry(root)
    if update != (name in state):
        raise ValueError(
            "update requires an existing plugin, install requires a new one"
        )
    if update:
        old = state[name][-1]
        if inspect(_location(root, name, old)) != old or _version(
            meta["version"]
        ) <= _version(old["version"]):
            raise ValueError("modified installation or version did not increase")
    state.setdefault(name, []).append(meta)
    _validate(root, state, name)
    dest = _location(root, name, meta)
    if dest.exists():
        if inspect(dest) != meta or meta not in state[name][:-1]:
            raise ValueError("installation path occupied")
        state[name].remove(meta)
        _save(lock, state)
        return dest
    dest.mkdir(parents=True)
    try:
        for file, data in files.items():
            target = dest / file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        _save(lock, state)
    except Exception:
        shutil.rmtree(dest)
        raise
    return dest


def rollback(root, name):
    lock, state = _registry(root)
    if len(state.get(name, [])) < 2:
        raise ValueError("no previous plugin")
    versions = state[name]
    versions[-1], versions[-2] = versions[-2], versions[-1]
    _validate(root, state)
    _save(lock, state)
    return _location(root, name, versions[-1])


def remove(root, name):
    lock, state = _registry(root)
    if name not in state:
        raise ValueError("unknown plugin")
    versions = state.pop(name)
    _validate(root, state)
    owned = set()
    for meta in versions:
        dest = _location(root, name, meta)
        for file, digest in meta["files"].items():
            path = _child(dest, file)
            if path.is_file() and _hash(path.read_bytes()) == digest:
                owned.add(path)
    _save(lock, state)
    for path in owned:
        path.unlink()
        parent = path.parent
        while parent != root / ".agentc/plugins":
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent


def preview(root, components):
    files, conflicts, deps = set(), set(), set()
    for path in components:
        if path.parent.name != "templates" or not path.is_dir():
            raise ValueError("expected package/templates/component")
        meta = inspect(path.parent.parent)
        prefix = "templates/" + _slug(path.name) + "/"
        deps.update(meta["template_dependencies"].get(path.name, []))
        for file in meta["files"]:
            if not file.startswith(prefix):
                continue
            target = file[len(prefix) :]
            dest = _child(root, target)
            if (
                target in files
                or dest.exists()
                or any(p.is_file() for p in dest.parents)
            ):
                conflicts.add(target)
            files.add(target)
    for file in files:
        if any(parent.as_posix() in files for parent in Path(file).parents):
            conflicts.add(file)
    return {
        "files": sorted(files),
        "conflicts": sorted(conflicts),
        "requires_approval": sorted(deps),
    }


def active_components(root):
    """Expose only validated, active, pinned metadata to planning."""
    _, state = _registry(root)
    _validate(root, state)
    result = {}
    for name, history in sorted(state.items()):
        item = history[-1]
        groups = {}
        for filename in item["files"]:
            kind, _, path = filename.partition("/")
            if kind in {"skills", "agents", "workflows", "templates", "tests"} and path:
                groups.setdefault(kind, set()).add(path.split("/")[0])
        result[name] = {
            "version": item["version"],
            "sha256": item["sha256"],
            "components": {k: sorted(v) for k, v in groups.items()},
            "support": "planning",
        }
    return result


def platform_contract(root, name, language="en"):
    """The active installation must match the reviewed, bundled pack."""
    _slug(name)
    pack = domain_pack({"domain": name, "conversation_language": language})
    pin = active_components(root).get(name)
    if not pin or pin["sha256"] != inspect(PACKS / name)["sha256"]:
        raise ValueError("install the matching bundled domain pack first")
    return dict(pin, domain=name, acceptance=pack["acceptance"],
                expert_review=pack["expert_review"], platforms=pack.get("platforms", {}))


def compose(root, selections, *, approved=None, dependencies=()):
    """Plan or apply explicitly selected plugin/component pairs. Never run code."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("expected project directory")
    root = root.resolve()
    _, state = _registry(root)
    _validate(root, state)
    components, contents, pins = [], {}, {}
    for selection in selections:
        name, sep, component = selection.partition("/")
        if not sep or _slug(name) not in state:
            raise ValueError("expected installed plugin/component")
        item = state[name][-1]
        path = _location(root, name, item)
        meta, data = _snapshot(path)
        if meta != item:
            raise ValueError("plugin changed since inspection")
        prefix = "templates/" + _slug(component) + "/"
        files = {f[len(prefix):]: b for f, b in data.items() if f.startswith(prefix)}
        if not files:
            raise ValueError("unknown or empty component")
        for target in files:
            if any(p.startswith(".") for p in Path(target).parts):
                raise ValueError("hidden files and project settings are protected")
        pins[selection] = item["sha256"]
        contents.update(files)
        components.append(path / "templates" / component)
    report = preview(root, components)
    report.update(project=str(root), pins=pins, applied=False)
    report["sha256"] = _hash(json.dumps(report, sort_keys=True).encode())
    if approved is None:
        return report
    if approved != report["sha256"] or report["conflicts"]:
        raise ValueError("stale preview or conflicting template paths")
    if sorted(set(dependencies)) != report["requires_approval"]:
        raise ValueError("approve exactly the declared dependencies")
    # O_EXCL under pinned directory descriptors keeps writes inside the project.
    created = []
    dirs = {}
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    dirs[Path(".")] = os.open(root, flags)
    try:
        for file, data in sorted(contents.items()):
            parent = Path(".")
            for part in Path(file).parts[:-1]:
                child = parent / part
                if child not in dirs:
                    try:
                        os.mkdir(part, dir_fd=dirs[parent])
                        created.append((dirs[parent], part, os.rmdir))
                    except FileExistsError:
                        pass
                    dirs[child] = os.open(part, flags, dir_fd=dirs[parent])
                parent = child
            name = Path(file).name
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600,
                         dir_fd=dirs[parent])
            created.append((dirs[parent], name, os.unlink))
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
    except Exception:
        for directory, name, undo in reversed(created):
            try:
                undo(name, dir_fd=directory)
            except OSError:
                pass  # Preserve any unexpected additions for manual review.
        raise
    finally:
        for fd in dirs.values():
            os.close(fd)
    return dict(report, applied=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="action", required=True)
    domain = commands.add_parser("domain")
    domain.add_argument("name", choices=sorted(_DOMAINS))
    domain.add_argument("--language", choices=["ar", "en"], default="ar")
    commands.add_parser("preview").add_argument("components", type=Path, nargs="*")
    commands.add_parser("active")
    scope = commands.add_parser("contract")
    scope.add_argument("name", choices=sorted(_DOMAINS))
    scope.add_argument("--language", choices=["ar", "en"], default="ar")
    build = commands.add_parser("compose")
    build.add_argument("selections", nargs="*")
    build.add_argument("--approve-sha256")
    build.add_argument("--dependency", action="append", default=[])
    for action in ["remove", "rollback"]:
        commands.add_parser(action).add_argument("name")
    for action in ["inspect", "install", "update"]:
        cmd = commands.add_parser(action)
        cmd.add_argument("path", type=Path)
        if action != "inspect":
            cmd.add_argument("--approve-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.action == "domain":
            result = domain_pack(
                {"domain": args.name, "conversation_language": args.language}
            )
        elif args.action == "preview":
            result = preview(args.root, args.components)
        elif args.action == "active":
            result = active_components(args.root)
        elif args.action == "contract":
            result = platform_contract(args.root, args.name, args.language)
        elif args.action == "compose":
            result = compose(args.root, args.selections, approved=args.approve_sha256,
                             dependencies=args.dependency)
        elif args.action == "inspect":
            result = inspect(args.path)
        elif args.action in ("remove", "rollback"):
            result = (remove if args.action == "remove" else rollback)(
                args.root, args.name
            )
        else:
            result = install(
                args.root,
                args.path,
                args.approve_sha256,
                update=args.action == "update",
            )
        print(json.dumps(result, default=str, ensure_ascii=False, indent=2))
    except (ValueError, OSError, yaml.YAMLError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
