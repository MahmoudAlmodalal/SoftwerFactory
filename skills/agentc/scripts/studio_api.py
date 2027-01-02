"""Local project drafts for the CLI and the authenticated loopback Studio."""

import argparse
import importlib
import json
import re
import secrets
import sqlite3
import sys
import time
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agentc
import customize
import diagrams
import interview
import managers
import model_catalog
import plugins
import yaml
from customize import check
from design_gate import fingerprint

ASSETS = Path(__file__).resolve().parents[1] / "studio"
BUILTIN = "python-project"
LIMIT = 1_048_576
SERVICES = {
    "guided": "studio_guided",
    "run": "studio_run",
    "board": "studio_board",
    "profile": "studio_profiles",
    "connectors": "studio_connectors",
    "handoff": "studio_handoff",
    "permission": "studio_permissions",
    "github": "studio_github",
    "quality": "studio_quality",
}


class Conflict(ValueError):
    pass


def read(path, default=None):
    check(not path.is_symlink(), "Refusing linked file")
    if not path.exists():
        return default
    check(
        path.is_file() and path.stat().st_size <= LIMIT, "Invalid or oversized document"
    )
    return json.loads(path.read_text(encoding="utf8"))


def merge(doc, patch):
    """JSON merge patch. Arrays are replaced, null removes a local override."""
    if not isinstance(patch, dict):
        return patch
    result = dict(doc) if isinstance(doc, dict) else {}
    for k, v in patch.items():
        if v is None:
            result.pop(k, None)
        else:
            result[k] = merge(result.get(k), v)
    return result


def metadata(home):
    entries = yaml.safe_load((agentc.ROOT / "catalog.yaml").read_text())["entries"]
    return {
        "questions": {
            k: {"ar": v, "en": interview.ENGLISH[k]}
            for k, v in customize.LABELS.items()
        },
        "signals": interview.RULES,
        "fields": sorted(agentc.FIELDS),
        "skills": [
            {k: e[k] for k in ("id", "role", "category", "status", "responsibility")}
            for e in entries
            if e["kind"] == "skill" and e["status"] not in ("missing", "rejected")
        ],
        "categories": sorted({e["category"] for e in entries}),
        "hosts": managers.TOOLS,
        "modelHosts": list(managers.subscription.COMMANDS),
        "modelCatalog": model_catalog.catalog(home),
        "roles": customize.ROLES,
        "views": diagrams.VIEWS,
        "domains": sorted(
            p.parent.name for p in (agentc.ROOT / "packs").glob("*/manifest.yaml")
        ),
    }


class Workspace:
    def __init__(self, root, home):
        self.root = root.resolve(strict=True)
        self.home = home
        self.folder = self.root / ".agentc/discovery"
        self.store = self.root / ".agentc/studio"
        self.history = self.store / "history"
        self.draft = self.store / "draft.json"
        self.answers = self.folder / "answers.json"
        self.library = home / ".config/agentc/templates"

    def state(self):
        for path in (self.folder.parent, self.folder, self.store, self.history):
            check(not path.is_symlink(), "Refusing linked storage")
        saved = read(self.answers, {})
        draft = read(self.draft)
        previous = agentc.previous_revision(self.folder)
        revision = previous.name if previous else ""
        return {
            "project": self.root.name,
            "saved": saved,
            "doc": draft["doc"] if draft else saved,
            "draft": bool(draft),
            "stale": bool(draft and draft["base"] != fingerprint(saved)),
            "revision": revision,
            "etag": fingerprint([str(self.root), saved, draft, revision]),
        }

    def templates(self):
        check(
            self.library.resolve() == self.library
            and not self.library.is_relative_to(self.root),
            "Use a separate, unlinked template directory",
        )
        return self.templates_for_home(self.home)

    @staticmethod
    def templates_for_home(home):
        library = home / ".config/agentc/templates"
        check(library.resolve() == library, "Refusing linked template directory")
        options = [{"name": BUILTIN, "version": 1}]
        for path in sorted(library.glob("*.json")):
            match = re.fullmatch(
                r"([A-Za-z][A-Za-z0-9_-]{0,48})\.([1-9][0-9]{0,8})\.json", path.name
            )
            if match and not path.is_symlink():
                options.append({"name": match[1], "version": int(match[2])})
        return options

    def template(self, name, version=None):
        versions = [x["version"] for x in self.templates() if x["name"] == name]
        check(versions, "Unknown template")
        version = max(versions) if version is None else version
        check(type(version) is int and version in versions, "Unknown version")
        path = (
            Path(__file__).with_name(BUILTIN + ".json")
            if name == BUILTIN
            else self.library / f"{name}.{version}.json"
        )
        return {"name": name, "version": version, "settings": read(path)}

    def publish(self, name, doc):
        check(
            customize.ID.fullmatch(name) and name != BUILTIN,
            "Use a new ASCII template ID",
        )
        version = 1 + max(
            [x["version"] for x in self.templates() if x["name"] == name], default=0
        )
        source = {**doc, "studio": doc.get("studio", {})}
        self.plan(source)
        data = customize.settings(source["studio"])
        prefs = doc.get("routing", {})
        merged = {**data["routing"], **prefs}
        for key in ("models", "assign"):
            merged[key] = {**data["routing"][key], **prefs.get(key, {})}
        data["routing"] = merged
        self.library.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.library / f"{name}.{version}.json"
        with path.open("x", encoding="utf8") as file:
            file.write(agentc.dump(data))
        return {"name": name, "version": version}

    def plan(self, doc, generate=False, *, preview=False):
        check(
            isinstance(doc, dict) and len(agentc.dump(doc).encode()) < LIMIT - 2048,
            "Invalid or oversized document",
        )
        agentc.normalize(doc)
        existing = any(
            p.name not in {".git", ".agentc", ".agents", ".claude"}
            for p in self.root.iterdir()
        )
        result = agentc.discover(self.root, doc, existing)
        if not preview:
            customize.validate_models(result, self.home, doc.get("studio", {}))
        if generate and (self.root / ".agentc/plugins.lock").is_file():
            result["extensions"] = plugins.active_components(self.root)
        agentc.prepare(result, self.root, self.home)
        previous = agentc.previous_revision(self.folder)
        agentc.schedule(result, previous)
        if generate:
            agentc.save_project(
                self.folder, result, None, previous, create_revision=True
            )
        return result

    def request(self, action, data):
        # The browser supplies proposals. Only the workspace selects project,
        # persisted policy, external storage and trusted coordinator endpoints.
        check(isinstance(action, str) and isinstance(data, dict), "Invalid request")
        if action == "models.refresh":
            check(not (self.home / ".cache/agentc/models.json").is_relative_to(self.root),
                  "Model cache must be outside the project")
            return model_catalog.catalog(self.home, refresh=True)
        group, _, _ = action.partition(".")
        if group in SERVICES:
            with agentc.project_lock(self.root):
                snapshot = self.state()
                if data.get("etag") and data["etag"] != snapshot["etag"]:
                    raise Conflict("Review the latest project before continuing")
            service = importlib.import_module(SERVICES[group])
            if action == "guided.start":
                check(data.get("etag") == snapshot["etag"] and not snapshot["draft"],
                      "Save and recheck the current workflow first")
                result = service.request(self.root, self.home, "guided.check", {"doc": snapshot["saved"]})
                check(result["ready"] and result["simulation"] == data.get("simulation"),
                      "Review a fresh readiness check")
                return importlib.import_module("studio_run").request(
                    self.root, self.home, "run.start", {"simulation": result["simulation"]}
                )
            return service.request(
                self.root, self.home, action, {**data, "saved": snapshot["saved"]}
            )
        with agentc.project_lock(self.root):
            return self._request(action, data)

    def _request(self, action, data):
        state = self.state()
        if data.get("patch") is not None:
            check(
                action in {"preview", "simulate", "draft", "save", "apply", "publish"},
                "Unexpected patch",
            )
        if action == "status":
            return {"etag": state["etag"]}
        if action == "state":
            history = sorted(
                (x.stem for x in self.history.glob("*.json") if x.stem.isdigit()),
                reverse=True,
            )
            return dict(
                **state, history=history, templates=self.templates(), meta=metadata(self.home)
            )
        if action == "template":
            return self.template(data["name"], data.get("version"))
        if action == "list":
            return self.templates()
        if action == "snapshot":
            check(re.fullmatch(r"[0-9]{1,22}", data["id"]), "Invalid revision")
            old = read(self.history / (data["id"] + ".json"))
            check(old is not None, "Unknown revision")
            return old
        doc = deepcopy(data.get("doc", state["doc"]))
        if "patch" in data:
            doc = merge(doc, data["patch"])
        if action == "simulate":
            import studio_simulation

            return studio_simulation.preview(self.root, self.home, doc)
        if action == "preview":
            plan = self.plan(doc, preview=True)
            plan["diagrams"]["sources"] = {
                key: diagrams.draw(key, plan["answers"])
                for key in plan["design_contracts"]
            }
            return plan
        if data.get("etag") != state["etag"]:
            raise Conflict("Project changed. Compare the current draft before writing.")
        if action == "discard":
            self.draft.unlink(missing_ok=True)
        elif action == "generate":
            check(
                not state["draft"] and doc == state["saved"],
                "Save the draft before generating",
            )
            return self.plan(doc, generate=True)
        else:
            if state["stale"] and not data.get("resolve"):
                raise Conflict("Saved answers changed. Compare both versions first.")
            if action == "apply":
                doc.setdefault("studio", {})["template"] = self.template(
                    data["name"], data.get("version")
                )
            if action == "restore":
                doc = self._request("snapshot", data)
            if action == "publish":
                return self.publish(data["name"], doc)
            result = self.plan(doc)
            if action in ("draft", "restore", "apply"):
                self.store.mkdir(mode=0o700, parents=True, exist_ok=True)
                payload = agentc.dump({"doc": doc, "base": fingerprint(state["saved"])})
                check(len(payload.encode()) <= LIMIT, "Draft too large")
                agentc.put(self.draft, payload)
            elif action == "save":
                self.history.mkdir(mode=0o700, parents=True, exist_ok=True)
                if state["saved"] != doc:
                    agentc.put(
                        self.history / f"{time.time_ns()}.json",
                        agentc.dump(state["saved"]),
                    )
                agentc.save_project(self.folder, result, doc)
                self.draft.unlink(missing_ok=True)
            else:
                raise ValueError("Unknown action")
        return self.state()


def server(workspace, port=0):
    from studio_projects import Projects

    if isinstance(workspace, Workspace):
        projects = Projects(workspace.home, workspace.root)
    else:
        projects = Projects(Path.home(), workspace)
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, content, mime="application/json"):
            if not isinstance(content, bytes):
                content = agentc.dump(content).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.headers.get("Host") != address:
                return self.reply(403, {})
            paths = {
                "/": ("index.html", "text/html"),
                "/src.js": ("src.js", "text/javascript"),
                "/src.css": ("src.css", "text/css"),
                **{
                    f"/vazirmatn-{s}-wght-normal.woff2": (
                        f"vazirmatn-{s}-wght-normal.woff2",
                        "font/woff2",
                    )
                    for s in ("arabic", "latin", "latin-ext")
                },
            }
            if self.path not in paths:
                return self.reply(404, {})
            filename, mime = paths[self.path]
            self.reply(200, (ASSETS / filename).read_bytes(), mime)

        def do_POST(self):
            if (
                self.path != "/api"
                or self.headers.get("Host") != address
                or self.headers.get("Origin") != "http://" + address
                or self.headers.get("Content-Type") != "application/json"
                or not secrets.compare_digest(
                    self.headers.get("X-Studio", "").encode(), token.encode()
                )
            ):
                return self.reply(403, {"error": "Invalid Studio session"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                check(0 < size <= LIMIT, "Invalid request size")
                body = json.loads(self.rfile.read(size))
                self.reply(200, projects.request(body["action"], body))
            except Conflict as exc:
                self.reply(409, {"error": str(exc)})
            except (
                ValueError,
                TypeError,
                AttributeError,
                IndexError,
                KeyError,
                OSError,
                RecursionError,
                sqlite3.Error,
                RuntimeError,
                yaml.YAMLError,
            ) as exc:
                self.reply(400, {"error": str(exc)[:500]})

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    address = f"127.0.0.1:{http.server_port}"
    return http, f"http://{address}/#{token}"


def cli(argv):
    group = argv[0]
    parser = argparse.ArgumentParser(prog="agentc " + group)
    parser.add_argument("--project", type=Path, default=None if group == "studio" else Path.cwd())
    if group == "studio":
        parser.add_argument("--port", type=int, default=0)
    else:
        actions = (
            ("list", "template", "publish", "apply")
            if group == "templates"
            else (
                "state",
                "status",
                "preview",
                "simulate",
                "draft",
                "save",
                "restore",
                "snapshot",
                "discard",
                "generate",
            )
        )
        parser.add_argument("action", choices=actions, nargs="?", default=actions[0])
        parser.add_argument("--input", help="JSON merge patch file, or - for stdin")
        parser.add_argument(
            "--etag", help="Revision from config state, required on writes"
        )
        parser.add_argument("--name")
        parser.add_argument("--version", type=int)
        parser.add_argument("--id")
        parser.add_argument("--resolve", action="store_true")
    args = parser.parse_args(argv[1:])
    if group == "studio":
        http, url = server(args.project, args.port)
        with http:
            print(url, flush=True)
            # The address stays alone on stdout for scripts; people get a hint.
            person = sys.stderr.isatty()
            if person:
                print("افتح الرابط أعلاه كاملًا في المتصفح. الرابط خاص بهذه الجلسة.\n"
                      "Open the full address above in your browser.\n"
                      "لإيقاف اللوحة اضغط Ctrl+C · Press Ctrl+C to stop.",
                      file=sys.stderr, flush=True)
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                if person:
                    print("\nأُغلقت اللوحة · Studio stopped.", file=sys.stderr)
    else:
        workspace = Workspace(args.project, Path.home())
        data = vars(args)
        if args.input:
            data["patch"] = (
                json.load(sys.stdin) if args.input == "-" else read(Path(args.input))
            )
            check(isinstance(data["patch"], dict), "Expected a JSON merge patch")
        print(agentc.dump(workspace.request(args.action, data)))
    return 0
