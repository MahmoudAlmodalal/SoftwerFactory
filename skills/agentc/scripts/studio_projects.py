"""Local Studio project registry. Workspace handles live only for this server."""

import os
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import agentc
import customize
import managers
import model_catalog
from customize import check
from policy import project_vault

DEFAULTS = {
    "language": "ar",
    "theme": "system",
    "default": "",
    "template": None,
    "routing": {},
}


def directory(value):
    check(isinstance(value, str) and value.strip(), "Choose a project folder")
    path = Path(value).expanduser()
    check(path.is_absolute(), "Enter an absolute path")
    return path


def identity(root):
    check(
        root.resolve(strict=True) == root and root.is_dir(),
        "Project folder moved or replaced",
    )
    stat = root.stat()
    return stat.st_dev, stat.st_ino


def pick():
    binary = shutil.which("zenity")
    check(
        binary and (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")),
        "Enter the folder path manually",
    )
    result = subprocess.run(
        [binary, "--file-selection", "--directory"],
        check=False,
        cwd="/",
        capture_output=True,
        text=True,
    )
    check(result.returncode in (0, 1), "Folder picker unavailable")
    return {"path": result.stdout.removesuffix("\n") if not result.returncode else ""}


def host_status(home):
    """Check local logins on demand. Never expose account details or tool output."""
    import subscription_runner

    report = {}
    for host in managers.TOOLS:
        binary = shutil.which(host)
        report[host] = "unverified" if binary else "missing"
        if not binary or host not in ("codex", "claude"):
            continue
        request = SimpleNamespace(host=host, target=SimpleNamespace(binary=binary))
        try:
            subscription_runner._check_login(
                request,
                "/",
                {"HOME": str(home), "PATH": os.defpath + ":" + os.getenv("PATH", "")},
                time.monotonic() + 4,
            )
            report[host] = "verified"
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            pass
    return report


class Projects:
    def __init__(self, home, initial=None):
        from studio_api import Workspace

        self.home = home.resolve()
        self.folder = self.home / ".config/agentc"
        self.file = self.folder / "studio.json"
        self.lock = threading.RLock()
        self.handles = {}
        self.initial = ""
        self.error = ""
        check(self.folder.resolve() == self.folder, "Refusing linked preferences")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        check(
            self.folder.stat().st_uid == os.geteuid()
            and not self.folder.stat().st_mode & 0o022,
            "Use private preferences",
        )
        with agentc.project_lock(self.folder):
            db = self.read()
            candidates = (
                [initial]
                if initial
                else [
                    Path(row["path"])
                    for row in sorted(
                        db["projects"],
                        key=lambda p: p["path"] != db["settings"]["default"],
                    )
                ]
            )
            for root in candidates:
                try:
                    w = Workspace(root, self.home)
                    check(initial is not None or root == w.root, "Project path changed")
                    self.initial = self.register(w, db)
                    self.write(db)
                    break
                except (ValueError, OSError, KeyError, TypeError, RuntimeError) as exc:
                    self.error = str(exc)
            if self.initial:
                self.error = ""

    def read(self):
        from studio_api import read

        check(self.folder.resolve() == self.folder, "Refusing linked preferences")
        return read(self.file, {"projects": [], "settings": DEFAULTS.copy()})

    def write(self, db):
        recent = [p["path"] for p in db["projects"] if not p["pinned"]]
        keep = set(recent[:20])
        db["projects"] = [
            p
            for p in db["projects"]
            if p["pinned"]
            or p["path"] in keep
            or p["path"] == db["settings"]["default"]
        ]
        check(
            self.folder.resolve() == self.folder and not self.file.is_symlink(),
            "Refusing linked preferences",
        )
        agentc.put(self.file, agentc.dump(db))

    def validate(self, root):
        ident = identity(root)
        for private in (
            self.folder,
            self.home / ".agentc-permissions",
            self.home / ".cache/agentc",
        ):
            check(
                not root.is_relative_to(private) and not private.is_relative_to(root),
                "Choose a project outside private storage",
            )
        check(
            os.access(root, os.R_OK | os.W_OK | os.X_OK),
            "Project folder is not accessible",
        )
        return ident

    def register(self, workspace, db):
        root = workspace.root
        ident = self.validate(root)
        workspace.request("state", {})
        rows = db["projects"]
        row = next((r for r in rows if r["path"] == str(root)), None)
        if row:
            rows.remove(row)
        rows.insert(0, row or {"path": str(root), "pinned": False})
        for key, (w, old) in self.handles.items():
            if w.root == root and ident == old:
                return key
        key = secrets.token_urlsafe(24)
        self.handles[key] = (workspace, ident)
        return key

    def workspace(self, key):
        check(isinstance(key, str) and key in self.handles, "Invalid Studio workspace")
        workspace, original = self.handles[key]
        check(
            identity(workspace.root) == original,
            "Project folder was replaced. Reopen it.",
        )
        return workspace

    def summary(self, row):
        from studio_api import read

        root = Path(row["path"])
        info = dict(row, name=root.name, available=False, run="")
        try:
            self.validate(root)
            info["available"] = True
            vault = project_vault(self.folder / "coordinator", root)
            if vault.resolve() == vault:
                latest = max(vault.glob("run-*.json"), default=None)
                if latest:
                    status = read(latest)["status"]
                    if status in (
                        "running",
                        "paused",
                        "waiting",
                        "unknown",
                        "success",
                        "failure",
                        "stopped",
                    ):
                        info["run"] = status
        except (ValueError, OSError, RuntimeError, TypeError, KeyError) as exc:
            info["error"] = str(exc)
        return info

    def listing(self, db):
        return {
            "projects": [
                self.summary(r)
                for r in sorted(db["projects"], key=lambda r: not r["pinned"])
            ],
            "settings": db["settings"],
            "initial": self.initial,
            "error": self.error,
        }

    def preferences(self, db, patch):
        check(
            isinstance(patch, dict) and patch.keys() <= DEFAULTS.keys(),
            "Unknown preference",
        )
        settings = db["settings"] | patch
        check(
            settings["language"] in ("ar", "en")
            and settings["theme"] in ("light", "dark", "system"),
            "Invalid appearance",
        )
        check(
            settings["default"] in ["", *(p["path"] for p in db["projects"])],
            "Unknown default project",
        )
        template = settings["template"]
        if template and "template" in patch:
            check(
                isinstance(template, dict)
                and set(template) == {"name", "version"}
                and isinstance(template["name"], str)
                and type(template["version"]) is int,
                "Invalid template",
            )
            from studio_api import Workspace

            check(
                template in Workspace.templates_for_home(self.home),
                "Unknown template",
            )
        check(
            template is None or isinstance(template, dict) and bool(template),
            "Invalid template",
        )
        routing = settings["routing"]
        if "routing" in patch:
            check(
                isinstance(routing, dict)
                and routing.keys() <= {"allowed", "assign", "models", "tokens"},
                "Invalid defaults",
            )
            check(
                isinstance(routing.get("assign", {}), dict)
                and routing.get("assign", {}).keys() <= set(customize.ROLES),
                "Invalid roles",
            )
            for host, model in routing.get("models", {}).items():
                model_catalog.validate_model(host, model, self.home)
            managers.team({"proposals": []}, routing, self.home)
        db["settings"] = settings

    def open(self, db, data, create):
        from studio_api import Workspace

        path = directory(data["path"])
        if create:
            name = data["name"]
            check(
                isinstance(name, str)
                and name.strip()
                and name not in (".", "..")
                and Path(name).name == name,
                "Choose a new folder name",
            )
            root = path.resolve(strict=True) / name
            check(not root.exists() and not root.is_symlink(), "Folder already exists")
            for private in (
                self.folder,
                self.home / ".agentc-permissions",
                self.home / ".cache/agentc",
            ):
                check(not root.is_relative_to(private), "Choose a different folder")
            root.mkdir(mode=0o700)
        else:
            root = path.resolve(strict=True)
        try:
            self.validate(root)
            w = Workspace(root, self.home)
            state = w.request("state", {})
            fresh = not state["draft"] and not w.answers.exists()
            if create:
                settings = db["settings"]
                doc = {
                    "mode": "new",
                    "name": name,
                    "studio": {},
                    "routing": settings["routing"],
                }
                if settings["template"]:
                    doc["studio"]["template"] = w.template(**settings["template"])
                w.request("draft", {"doc": doc, "etag": state["etag"]})
            else:
                w.request(
                    "preview", {"doc": {"mode": "existing"} if fresh else state["doc"]}
                )
            handle = self.register(w, db)
            return {
                "workspace": handle,
                "interview": fresh,
                "existing": fresh and not create,
            }
        except Exception:
            if create:
                try:
                    root.rmdir()  # Only an empty directory created by this request.
                except OSError:
                    pass
            raise

    def manage(self, db, action, data):
        from studio_api import Workspace

        if action == "settings.get":
            return db["settings"]
        if action == "settings.reset":
            db["settings"] = DEFAULTS.copy()
        elif action == "settings.save":
            self.preferences(db, data["settings"])
        elif action == "projects.list":
            return self.listing(db)
        elif action in ("projects.open", "projects.create"):
            result = self.open(db, data, action == "projects.create")
            self.write(db)
            return result
        elif action in ("projects.update", "projects.remove"):
            rows = db["projects"]
            row = next((p for p in rows if p["path"] == data["path"]), None)
            check(row is not None, "Unknown project")
            if action == "projects.remove":
                rows.remove(row)
            elif "newPath" in data:
                root = directory(data["newPath"]).resolve(strict=True)
                self.validate(root)
                check(
                    all(p["path"] != str(root) for p in rows if p is not row),
                    "Project already listed",
                )
                Workspace(root, self.home).request("state", {})
                row["path"] = str(root)
            else:
                check(type(data["pinned"]) is bool, "Expected pin status")
                row["pinned"] = data["pinned"]
            if db["settings"]["default"] == data["path"]:
                db["settings"]["default"] = row["path"] if row in rows else ""
        else:
            raise ValueError("Unknown Studio action")
        self.write(db)
        return self.listing(db)

    def request(self, action, data):
        check(isinstance(action, str), "Invalid action")
        if action == "projects.pick":
            return pick()
        if action == "settings.hosts":
            return host_status(self.home)
        if action.startswith(("projects.", "settings.")):
            with self.lock, agentc.project_lock(self.folder):
                return self.manage(self.read(), action, data)
        key = data.get("workspace", self.initial if action == "state" else None)
        workspace = self.workspace(key)
        result = workspace.request(action, data)
        if action == "state":
            result.update(workspace=key, path=str(workspace.root))
        return result
