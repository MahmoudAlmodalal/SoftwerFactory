"""Preview or manage a local AgentC skill installation. Never install dependencies."""

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
LINKS = {"codex": ".agents/skills/agentc", "claude": ".claude/skills/agentc"}
TARGET = "../../.agentc/current/skills/agentc"


def package(hosts):
    paths = [
        "LICENSE",
        "catalog.yaml",
        "skills/agentc/SKILL.md",
        "skills/agentc/scripts/agentc.py",
        "docs/architecture/render.cjs",
        "docs/architecture/template.html",
    ]
    for pattern in (
        "skills/agentc/scripts/*.py",
        "skills/agentc/scripts/*.json",
        "skills/agentc/scripts/factory_*.js",
        "skills/agentc/scripts/factory_*.html",
        "skills/agentc/studio/*",
        "skills/agentc/references/*.md",
        "packs/*/manifest.yaml",
    ):
        paths.extend(str(file.relative_to(ROOT)) for file in ROOT.glob(pattern))
    files = {}
    for name in sorted(set(paths)):
        path = ROOT / name
        if path.resolve() != path or not path.is_file():
            raise ValueError("Missing or linked resource")
        files[name] = path.read_bytes()
    if not files["catalog.yaml"].startswith(b"schema: 1\n"):
        raise ValueError("Unsupported catalog")
    receipt = {
        "hosts": hosts,
        "files": {p: sha256(data).hexdigest() for p, data in files.items()},
    }
    files["receipt.json"] = json.dumps(receipt, sort_keys=True).encode()
    return "setup-" + sha256(files["receipt.json"]).hexdigest(), files


def linked(path, target):
    return path.is_symlink() and os.readlink(path) == target


def inspect_snapshot(current):
    version = os.readlink(current)
    if not re.fullmatch(r"setup-[0-9a-f]{64}(?:\.[0-9]+)?", version):
        raise ValueError("Unknown installation")
    root = current.parent / version
    receipt = root / "receipt.json"
    if root.is_symlink() or receipt.is_symlink() or not receipt.is_file():
        raise ValueError("Missing receipt")
    raw = receipt.read_bytes()
    if version.partition(".")[0] != "setup-" + sha256(raw).hexdigest():
        raise ValueError("Invalid receipt")
    manifest = json.loads(raw)
    unchanged = []
    for name, digest in manifest["files"].items():
        path = root / name
        if not path.is_relative_to(root) or ".." in path.parts:
            raise ValueError("Unsafe receipt")
        if (
            path.resolve() == path
            and path.is_file()
            and sha256(path.read_bytes()).hexdigest() == digest
        ):
            unchanged.append(path)
    expected = {root / name for name in manifest["files"]} | {receipt}
    clean = len(unchanged) == len(manifest["files"]) and all(
        not path.is_symlink() and (path.is_dir() or path in expected)
        for path in root.rglob("*")
    )
    return root, manifest["hosts"], unchanged, clean


def remove_snapshot(root, unchanged):
    for path in [*unchanged, root / "receipt.json"]:
        path.unlink()
        parent = path.parent
        while parent.is_relative_to(root):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent


def manage(args):
    project = args.project.resolve()
    hosts = list(LINKS) if args.host == "both" else [args.host]
    links = [LINKS[h] for h in hosts]
    state = project / ".agentc"
    current = state / "current"
    parents = [state]
    for link in links:
        directory = (project / link).parent
        parents.extend((directory.parent, directory))
    if any(p.is_symlink() for p in parents):
        raise ValueError("Unsafe parent link")
    removing = args.action == "uninstall"
    version, files = package(hosts) if not removing else ("", {})
    old = None
    unchanged = []
    clean = False
    if current.is_symlink():
        old, previous_hosts, unchanged, clean = inspect_snapshot(current)
        if hosts != previous_hosts:
            raise ValueError("Different host selection")
    intact = all(linked(project / link, TARGET) for link in links)
    installed = old is not None and intact and clean
    up_to_date = installed and old.name.partition(".")[0] == version
    # An inactive snapshot can still contain local edits or bytecode.
    dest = state / version
    if up_to_date:
        dest = old
    elif not removing:
        suffix = 0
        while os.path.lexists(dest):
            suffix += 1
            dest = state / f"{version}.{suffix}"
        version = dest.name
    checks = {
        "Python >= 3.10": sys.version_info >= (3, 10),
        "PyYAML": removing or importlib.util.find_spec("yaml") is not None,
        "Linux": sys.platform == "linux",
        "project": project.is_dir() and project not in (Path.home(), Path("/"), ROOT),
        "directories": all(not p.exists() or p.is_dir() for p in parents),
    }
    if args.action == "install" and not up_to_date:
        checks["paths free"] = not any(
            os.path.lexists(p) for p in [current, dest, *(project / l for l in links)]
        )
    if args.action == "upgrade" and not up_to_date:
        checks["safe upgrade"] = clean and intact and not os.path.lexists(dest)
    if removing:
        checks["receipt"] = bool(old)
    # Preview the exact owned paths only. Never dump project files or settings.
    changes = {}
    if args.action != "doctor" and not up_to_date and all(checks.values()):
        if not removing:
            changes["write_snapshot"] = sorted(files)
            if not old:
                changes["create_links"] = links
        else:
            changes["remove_links"] = [
                link for link in links if linked(project / link, TARGET)
            ]
        changes["pointer"] = "remove" if removing else "switch" if old else "create"
        if old:
            changes["remove_from_active"] = sorted(
                [str(path.relative_to(old)) for path in unchanged] + ["receipt.json"]
            )
    optional = optional_tools()
    print(
        json.dumps(
            {
                "action": args.action,
                "apply": args.apply,
                "links": links,
                "changes": changes,
                "required": checks,
                "hosts": {h: bool(shutil.which(h)) for h in hosts},
                "optional": optional,
                "rendering": "unverified" if all(optional.values()) else "source-only",
                "python": list(sys.version_info[:3]),
                "host_sessions": "unverified",
                "installed": installed,
                "matches_source": up_to_date if not removing else None,
                "active": old.name if old else None,
                "modified": bool(old and not clean),
                "snapshot": None if removing else ".agentc/" + version,
                "pointer": ".agentc/current",
            },
            indent=2,
        )
    )
    if not all(checks.values()):
        return 1
    if args.action == "doctor":
        return int(not installed)
    if not args.apply or up_to_date:
        return 0
    if removing:
        for link in links:
            path = project / link
            if linked(path, TARGET):
                path.unlink()
        current.unlink()
        remove_snapshot(old, unchanged)
        return 0
    state.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=state) as tmp:
        staged = Path(tmp) / "snapshot"
        for name, data in files.items():
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        staged.rename(dest)
        created = []
        try:
            if old:
                switch = Path(tmp) / "switch"
                switch.symlink_to(version)
                switch.replace(current)
            else:
                for link in links:
                    path = project / link
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.symlink_to(TARGET)
                    created.append(path)
                current.symlink_to(version)
        except BaseException:
            if not linked(current, version):
                for path in created:
                    path.unlink()
                shutil.rmtree(dest)
            raise
        if old:
            remove_snapshot(old, unchanged)
    return 0


def optional_tools():
    cache = Path.home() / ".cache"
    modules = os.getenv("NODE_PATH", str(cache / "agentc-tools/node_modules"))
    browser = os.getenv("AGENTC_CHROMIUM") or "chromium"
    found = shutil.which(browser)
    if not found and not os.getenv("AGENTC_CHROMIUM"):
        found = any(
            (cache / "ms-playwright").glob(
                "chromium_headless_shell-*/*/chrome-headless-shell"
            )
        )
    return {
        "node": bool(shutil.which("node")),
        "chromium": bool(found),
        **{
            name: any(
                (Path(base) / name / "package.json").is_file()
                for base in modules.split(os.pathsep)
                if base
            )
            for name in ("mermaid", "playwright-core")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["install", "doctor", "upgrade", "uninstall"],
        nargs="?",
        default="install",
    )
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--host", choices=[*LINKS, "both"], default="both")
    args = parser.parse_args()
    try:
        return manage(args)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, AttributeError):
        print(
            "Check project paths, --host selection, permissions and package format.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
